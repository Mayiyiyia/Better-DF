"""账号队列运行器：登录 → 进入游戏 → 特勤处 → 四部门循环 → 退出。"""

from __future__ import annotations

import copy
import logging
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from .crafting import CraftStateStore
from .logging_setup import mask_qq
from .flows.desktop import DesktopFlow
from .state_machine import CaptchaRequired, GameUpdateRequired
from .models import AppData
from .notifications import AccountReport, NotificationService, RunReport
from .preflight import item_db_error
from .constants import TEMPLATE_DIR
from .run_control import RunControl, RunStopped
from .template_registry import log_template_check

logger = logging.getLogger(__name__)

EventSink = Callable[[str, str], None]
ItemProvider = Callable[[str], str]
ProgressSink = Callable[[str, str, str], None]


@dataclass
class RunSummary:
    total: int = 0
    ok: int = 0
    failed: int = 0
    skipped: int = 0
    stopped: bool = False

    def describe(self) -> str:
        state = "任务已停止" if self.stopped else "整个脚本结束"
        text = f"{state}：成功 {self.ok} / 失败 {self.failed} / 共 {self.total}"
        if self.skipped:
            text += f"（跳过 {self.skipped}）"
        return text


def _duration_text(seconds: float) -> str:
    seconds = max(0, int(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours} 小时 {minutes} 分 {secs} 秒"
    if minutes:
        return f"{minutes} 分 {secs} 秒"
    return f"{secs} 秒"


def runnable_accounts(data: AppData) -> list:
    """跳过列表顶部的停用账号，从第一个启用账号开始；之后遇到停用就结束。

    例如：[停用, 停用, 启用A, 启用B, 停用] → [A, B]。
    """
    result = []
    started = False
    for account in data.accounts:
        if not started:
            if not account.enabled:
                continue
            started = True
        if not account.enabled:
            break
        result.append(account)
    return result


class AccountRunner:
    def __init__(
        self,
        data: AppData,
        craft_store: CraftStateStore,
        *,
        launcher: str,
        control: RunControl | None = None,
        on_event: EventSink | None = None,
        item_provider: ItemProvider | None = None,
        item_consumer: Callable[[str], None] | None = None,
        on_progress: ProgressSink | None = None,
        notifier: NotificationService | None = None,
    ) -> None:
        self.data = data
        self.craft_store = craft_store
        self.launcher = launcher
        self.control = control or RunControl()
        self.on_event = on_event
        self.item_provider = item_provider
        self.item_consumer = item_consumer
        self.on_progress = on_progress
        # 通知服务由 GUI worker / headless 构造注入；None 表示不发通知。
        self.notifier = notifier
        self._summary: RunSummary | None = None
        self._account_reports: list[AccountReport] = []
        self._current_report: AccountReport | None = None
        self._account_started = 0.0
        self._captcha = False
        self._report_message = ""
        self._run_started_at: datetime | None = None
        self._finish_notified = False

    def _emit(self, level: str, message: str, account: str = "") -> None:
        text = f"[{account}] {message}" if account else message
        logger.log(getattr(logging, level.upper(), logging.INFO), text)
        if self.on_event is not None:
            try:
                self.on_event(level.upper(), text)
            except Exception:
                pass

    def _progress(self, account_id: str, phase: str, message: str) -> None:
        if self.on_progress is not None:
            try:
                self.on_progress(account_id, phase, message)
            except Exception:
                pass

    # ---------------------------------------------------------------- 通知报告
    def _prepare_reports(self, accounts: list, *, error: str = "") -> None:
        self._account_reports = [
            AccountReport(
                name=account.name or f"账号 {index:02d}",
                qq_masked=mask_qq((account.identity or "").strip()),
                status="not_run",
                phase="config" if error else "",
                error=error,
            )
            for index, account in enumerate(accounts, start=1)
        ]

    def account_results(self) -> list[tuple[str, str, str]]:
        """逐账号结果（名称, 状态, 失败原因），供无界面模式输出报告明细。

        状态取 AccountReport.status：success/failed/stopped/not_run 等。
        名称为用户设置的账号名（默认账号+QQ前三位），不含完整 QQ。
        """
        return [
            (item.name, item.status, item.error or "")
            for item in self._account_reports
        ]

    def _notify_start(self) -> None:
        if self.notifier is None:
            return
        report = RunReport(
            event="start",
            result="running",
            total=len(self._account_reports),
            accounts=[
                AccountReport(
                    name=item.name, qq_masked=item.qq_masked, status="running"
                )
                for item in self._account_reports
            ],
            started_at=self._run_started_at,
        )
        try:
            self.notifier.notify_start(report)
        except Exception as exc:  # 通知失败隔离，不影响任务
            logger.warning("开始通知发送失败（已忽略）：%s", exc)

    def _notify_account_failure(self, report: AccountReport) -> None:
        if self.notifier is None:
            return
        try:
            self.notifier.notify_account_failure(copy.deepcopy(report))
        except Exception as exc:
            logger.warning("账号失败通知发送失败（已忽略）：%s", exc)

    def _notify_finish_once(self, started: float) -> None:
        """结束通知恰好一次：所有返回/异常路径都经 run() 的 finally。"""
        if self._finish_notified or self.notifier is None:
            return
        self._finish_notified = True
        summary = self._summary or RunSummary()
        if self._captcha:
            result = "captcha"
        elif summary.stopped:
            result = "stopped"
        elif summary.failed == 0 and summary.ok > 0:
            result = "success"
        elif summary.ok > 0:
            result = "partial"
        else:
            result = "failed"
        report = RunReport(
            event="finish",
            result=result,
            total=max(summary.total, len(self._account_reports)),
            ok=summary.ok,
            failed=summary.failed,
            skipped=summary.skipped,
            stopped=summary.stopped,
            duration_seconds=time.monotonic() - started,
            accounts=self._account_reports,
            message=self._report_message,
            started_at=self._run_started_at,
            finished_at=datetime.now(),
        )
        try:
            self.notifier.notify_finish(report)
        except Exception as exc:  # 通知失败隔离，不影响任务/退出码
            logger.warning("结束通知发送失败（已忽略）：%s", exc)

    def run(self, *, loop: bool = False) -> RunSummary:
        """运行账号队列；结束通知在所有路径恰好发一次（同步）。"""
        started = time.monotonic()
        self._run_started_at = datetime.now()
        self._finish_notified = False
        self._captcha = False
        self._report_message = ""
        self._account_reports = []
        self._current_report = None
        try:
            return self._run_once(loop=loop)
        except Exception as exc:
            # 未预期异常也要落报告：当前账号记失败，其余未运行。
            current = self._current_report
            if current is not None and current.status == "running":
                current.status = "failed"
                current.error = str(exc)
                current.duration_seconds = time.monotonic() - self._account_started
                if self._summary is not None:
                    self._summary.failed += 1
            if not self._report_message:
                self._report_message = f"运行异常：{exc}"
            raise
        finally:
            self._notify_finish_once(started)

    def _run_once(self, *, loop: bool = False) -> RunSummary:
        """按界面顺序跑连续启用的账号；下一个停用/不存在时结束整个任务。

        loop 参数保留给旧调用方，但不再改变账号队列：队列结束即任务结束。
        """
        del loop
        summary = RunSummary()
        self._summary = summary
        started = time.monotonic()

        if not self.launcher:
            accounts = runnable_accounts(self.data)
            self._prepare_reports(accounts, error="未设置启动器路径，任务未开始")
            self._report_message = "未设置三角洲启动器路径，任务未开始"
            self._emit("ERROR", "未设置三角洲启动器路径，请先到设置页选择官方启动器 exe")
            summary.total = len(accounts)
            summary.failed = len(accounts)
            self._emit(
                "INFO",
                f"===== 任务未开始：成功 0 / 失败 {summary.failed} / 共 {summary.total} =====",
            )
            return summary

        flow = DesktopFlow(self.launcher, control=self.control)
        try:
            accounts = runnable_accounts(self.data)
            self._prepare_reports(accounts)
            if not accounts:
                self._report_message = "没有可运行账号，任务未开始"
                self._emit(
                    "WARNING",
                    "从上到下没有可运行账号（列表为空或第一个账号已停用），任务结束",
                )
                return summary

            self._emit("INFO", f"===== 任务开始：可运行账号 {len(accounts)} 个 =====")
            log_template_check(TEMPLATE_DIR)  # 缺失模板显式警告，不再静默回退 OCR
            # 启动自检：物品库缺失在登录前快速失败（打包漏文件防线）。
            db_error = item_db_error()
            if db_error:
                for item in self._account_reports:
                    item.phase = "config"
                    item.error = "物品库文件缺失，登录前已停止"
                self._report_message = "物品库文件缺失，登录前已停止，任务未开始"
                self._emit("ERROR", db_error)
                summary.total = len(accounts)
                summary.failed = len(accounts)
                self._emit(
                    "INFO",
                    f"===== 任务未开始：成功 0 / 失败 {summary.failed} / 共 {summary.total} =====",
                )
                return summary

            self._notify_start()

            def next_or_stop(current, label: str) -> bool:
                """当前账号结束后，按界面顺序判断是否还有可运行的下一个账号。"""
                raw = self.data.accounts
                try:
                    position = next(
                        index for index, item in enumerate(raw) if item.id == current.id
                    )
                except StopIteration:
                    position = -1
                if position < 0 or position + 1 >= len(raw):
                    self._emit("INFO", "没有下一个账号，任务结束", label)
                    return False
                following = raw[position + 1]
                following_label = following.name or f"账号 {position + 2:02d}"
                if not following.enabled:
                    self._emit(
                        "WARNING",
                        f"下一个账号「{following_label}」已停用，任务结束",
                        label,
                    )
                    return False
                self._emit("INFO", f"下一个账号：{following_label}", label)
                return True

            for index, account in enumerate(accounts, start=1):
                self.control.checkpoint()
                label = account.name or f"账号 {index:02d}"
                account_report = self._account_reports[index - 1]

                # 运行中在界面停用了下一个账号：不跳过，直接结束整个任务。
                if not account.enabled:
                    account_report.phase = "config"
                    account_report.error = "账号已停用，任务结束，未运行"
                    self._emit(
                        "WARNING", f"===== 账号「{label}」已停用，任务结束 ====="
                    )
                    break

                summary.total += 1
                qq = (account.identity or "").strip()
                flow_steps = self.data.settings.flow_steps or ["login"]
                needs_login = "login" in flow_steps
                if needs_login and not qq.isdigit():
                    account_report.status = "failed"
                    account_report.phase = "login"
                    account_report.error = "QQ 号无效"
                    self._notify_account_failure(account_report)
                    self._emit(
                        "ERROR",
                        f"===== 账号失败（{index}/{len(accounts)}）：QQ 号无效 =====",
                        label,
                    )
                    self._progress(account.id, "failed", "QQ 号无效")
                    summary.failed += 1
                    if not next_or_stop(account, label):
                        break
                    continue

                account_started = time.monotonic()
                self._account_started = account_started
                account_report.status = "running"
                self._current_report = account_report
                self._emit(
                    "INFO",
                    f"===== 账号开始（{index}/{len(accounts)}）=====",
                    label,
                )
                self._emit("INFO", f"流程：{' → '.join(flow_steps)}", label)
                logged_out = False
                try:
                    for step in flow_steps:
                        self.control.checkpoint()
                        account_report.phase = step
                        step_started = time.monotonic()
                        self._emit("INFO", f"阶段开始：{step}", label)
                        if step == "login":
                            self._progress(account.id, "login", "登录中")
                            self._emit("INFO", f"===== 登录阶段（账号 {mask_qq(qq)}）=====", label)
                            # 登录只尝试一次：点前校验、只点一次、等转移；
                            # 失败即停报，整轮重试交 AutoMAS 外层，不原地连点。
                            try:
                                flow.login(qq, switching=index > 1)
                            except (CaptchaRequired, GameUpdateRequired):
                                raise
                            except Exception as exc:
                                self._emit(
                                    "ERROR",
                                    f"登录失败（只尝试一次，不原地重试）：{exc}",
                                    label,
                                )
                                raise
                        elif step == "enter_game":
                            self._progress(account.id, "game", "进入游戏")
                            self._emit(
                                "INFO", "正在进入游戏（关弹窗 → 模式页/主页面导航 → 特勤处）", label
                            )
                            flow.enter_game()
                        elif step == "enter_stronghold":
                            self._progress(account.id, "stronghold", "进入特勤处")
                            self._emit("INFO", "正在进入特勤处（等待四部门名称）", label)
                            flow.enter_stronghold()
                        elif step == "craft_cycle":
                            self._progress(account.id, "cycle", "领取/制造中")
                            self._emit("INFO", "开始四部门领取/续造", label)
                            outcome = flow.cycle(
                                label,
                                item_provider=self.item_provider,
                                item_consumer=self.item_consumer,
                                control=self.control,
                            )
                            # 新返回 CycleOutcome（下次时间+部门明细）；
                            # 兼容旧返回（datetime/None）。
                            due = getattr(outcome, "due_at", outcome)
                            departments = getattr(outcome, "departments", None)
                            if departments:
                                account_report.departments = list(departments)
                            if due is not None:
                                account_report.next_due = due
                                self._emit(
                                    "INFO",
                                    f"本账号下次处理：{due:%m-%d %H:%M}",
                                    label,
                                )
                        elif step == "logout":
                            self._progress(account.id, "logout", "退出中")
                            flow.logout()
                            logged_out = True
                        else:
                            self._emit("WARNING", f"未知流程步骤：{step}，跳过", label)
                        self._emit(
                            "INFO",
                            f"阶段完成：{step}，耗时 {_duration_text(time.monotonic() - step_started)}",
                            label,
                        )

                    account_report.status = "success"
                    account_report.phase = "done"
                    account_report.duration_seconds = (
                        time.monotonic() - account_started
                    )
                    self._progress(account.id, "done", "完成")
                    self._emit(
                        "SUCCESS",
                        f"===== 账号完成（{index}/{len(accounts)}），用时 "
                        f"{_duration_text(time.monotonic() - account_started)} =====",
                        label,
                    )
                    summary.ok += 1
                except RunStopped:
                    raise
                except GameUpdateRequired:
                    raise
                except CaptchaRequired as exc:
                    # 用户决定：验证码关启动器、该账号失败、继续下一个。
                    account_report.status = "failed"
                    account_report.error = "检测到验证码，已关闭启动器，跳过该账号"
                    account_report.duration_seconds = (
                        time.monotonic() - account_started
                    )
                    self._notify_account_failure(account_report)
                    self._emit(
                        "ERROR",
                        f"===== 账号失败（{index}/{len(accounts)}）：检测到验证码，"
                        "关闭启动器，继续下一个账号 =====",
                        label,
                    )
                    summary.failed += 1
                    try:
                        flow.close_launcher()
                    except Exception as close_exc:
                        logger.warning("关闭启动器失败：%s", close_exc)
                    logged_out = True  # 启动器已关，finally 不再退出游戏
                except Exception as exc:
                    account_report.status = "failed"
                    account_report.error = str(exc)
                    account_report.duration_seconds = (
                        time.monotonic() - account_started
                    )
                    if not account_report.departments:
                        partial = getattr(flow, "last_department_reports", None)
                        if partial:
                            account_report.departments = list(partial)
                    self._notify_account_failure(account_report)
                    logger.exception("账号执行失败: %s", label)
                    self._progress(account.id, "failed", f"失败：{exc}")
                    self._emit(
                        "ERROR",
                        f"===== 账号失败（{index}/{len(accounts)}）：{exc} =====",
                        label,
                    )
                    summary.failed += 1
                finally:
                    if not logged_out:
                        try:
                            flow.logout()
                        except Exception as exc:
                            logger.warning("退出游戏/启动器失败：%s", exc)

                self._current_report = None
                if not next_or_stop(account, label):
                    break
        except GameUpdateRequired as exc:
            summary.stopped = True
            self._report_message = f"游戏需要更新，任务结束：{exc}，请手动更新后再运行"
            current = self._current_report
            if current is not None and current.status == "running":
                current.status = "failed"
                current.error = str(exc)
                current.duration_seconds = time.monotonic() - self._account_started
                if not current.departments:
                    partial = getattr(flow, "last_department_reports", None)
                    if partial:
                        current.departments = list(partial)
            self._emit("ERROR", f"===== 游戏需要更新，任务结束：{exc} =====")
        except RunStopped:
            summary.stopped = True
            self._report_message = "收到结束请求，任务已停止"
            current = self._current_report
            if current is not None and current.status == "running":
                current.status = "stopped"
                current.error = "收到结束请求"
                current.duration_seconds = time.monotonic() - self._account_started
                if not current.departments:
                    partial = getattr(flow, "last_department_reports", None)
                    if partial:
                        current.departments = list(partial)
            self._emit("WARNING", "===== 收到结束请求，任务已停止 =====")
        finally:
            self._emit(
                "INFO",
                f"===== {summary.describe()}，总用时 "
                f"{_duration_text(time.monotonic() - started)} =====",
            )
        return summary
