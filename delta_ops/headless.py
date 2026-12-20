"""无界面运行入口：供 AUTO-MAS 等外部调度器调用。

约定：
- 一次运行只处理当前数据目录里的账号；AUTO-MAS 为每个用户下发独立 data/。
- 结束时写固定标记，供调度器按日志判断成功/失败：
    [BetterDF] RUN_DONE ok=<成功数> fail=<失败数> total=<总数>
- 退出码：0=全部成功，1=有失败/被停止，2=配置或权限错误。

这个模块不创建 Qt，不弹窗，不启动悬浮窗。日志同时写入：
- logs/betterdf.log（人类查看）
- logs/automas/YYYY-MM-DD.log（外部调度器监控，按日滚动）
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta
from typing import Callable

from .admin import is_admin
from .constants import LOG_DIR
from .crafting.queue import consume, next_item
from .crafting.store import CraftStateStore
from .logging_setup import (
    SanitizingFilter,
    StructuredFormatter,
    flush_logs,
    get_logger,
    mask_qq,
    setup_logging,
)
from .launcher_finder import find_launcher, is_valid_launcher
from .models import AppData
from .notifications import NotificationService
from .preflight import item_db_error
from .runner import AccountRunner, runnable_accounts
from .storage import Store

logger = get_logger(__name__)

# AUTO-MAS 的日志监控按日期滚动，并要求文件名能按 LogPathFormat 解析。
_INTEGRATION_DIR = LOG_DIR


def _attach_integration_log() -> logging.Handler:
    """额外写一份按日期命名的日志，供外部调度器稳定监控。

    文件：logs/YYYY-MM-DD.log
    行格式与主日志一致，AUTO-MAS 用 LogPathFormat=%Y-%m-%d、
    LogTimeStart=1 / LogTimeEnd=19、LogTimeFormat=%Y-%m-%d %H:%M:%S 读取。
    """
    _INTEGRATION_DIR.mkdir(parents=True, exist_ok=True)
    # 主日志文件必须存在（AutoMAS 监控 betterdf.log）；入口未初始化时补上。
    root = logging.getLogger("delta_ops")
    if not any(isinstance(h, logging.FileHandler) for h in root.handlers):
        setup_logging()
    # 无界面入口至少输出 INFO，否则 RUN_START/RUN_DONE 标记不会进日志。
    if logger.getEffectiveLevel() > logging.INFO:
        logger.setLevel(logging.INFO)
    path = _INTEGRATION_DIR / f"{datetime.now():%Y-%m-%d}.log"
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setLevel(logging.INFO)
    # 与主日志同一结构化格式：前 19 字符为 %Y-%m-%d %H:%M:%S。
    handler.setFormatter(StructuredFormatter())
    handler.addFilter(SanitizingFilter())
    # 挂到根业务 logger，子模块日志（delta_ops.*）也能进入日期日志。
    root = logging.getLogger("delta_ops")
    root.addHandler(handler)
    handler._betterdf_root = root  # type: ignore[attr-defined]

    # 只保留最近 14 天，避免长期运行堆积。
    cutoff = datetime.now() - timedelta(days=14)
    for item in _INTEGRATION_DIR.glob("*.log"):
        try:
            if datetime.strptime(item.stem, "%Y-%m-%d") < cutoff:
                item.unlink()
        except (ValueError, OSError):
            pass
    return handler


_RESULT_LABELS = {
    "success": "成功√",
    "failed": "失败×",
    "stopped": "已停止×",
    "not_run": "未运行－",
    "running": "未完成×",
}


def account_result_lines(results: list[tuple[str, str, str]]) -> list[str]:
    """逐账号结果明细行，供 AutoMAS 推送日志采集进任务报告。

    格式：[BetterDF] ACCOUNT_RESULT <账号名> 成功√ / 失败×（原因）
    AutoMAS 通用脚本开启「推送日志采集」并配一条 split 规则
    （match/head 均为 ACCOUNT_RESULT，headInclude=true）即可把
    「账号名 成功√」采集进报告；不配也不影响 RUN_DONE 成败判定。
    """
    lines = []
    for name, status, error in results:
        label = _RESULT_LABELS.get(status, "失败×")
        line = f"[BetterDF] ACCOUNT_RESULT {name} {label}"
        reason = " ".join(str(error or "").split())[:60]
        if reason and status != "success":
            line += f"（{reason}）"
        lines.append(line)
    return lines


def select_accounts(data: AppData, account: str) -> list | None:
    """按名称或 QQ 过滤账号；未指定时返回全部账号。

    返回 None 表示指定账号不存在，调用方应作为配置错误退出。
    """
    target = (account or "").strip()
    if not target:
        return list(data.accounts)
    matches = [
        item
        for item in data.accounts
        if target in {item.name, item.identity}
    ]
    return matches or None


def _item_provider(data: AppData) -> Callable[[str], str]:
    def provide(department: str) -> str:
        queue = data.settings.department_queues.get(department) or []
        return next_item(queue)

    return provide


def _item_consumer(data: AppData, store: Store) -> Callable[[str], None]:
    def consume_item(department: str) -> None:
        queue = data.settings.department_queues.get(department) or []
        if consume(queue):
            remaining = next_item(queue)
            data.settings.department_items[department] = [remaining] if remaining else []
            try:
                store.save(data)
            except Exception as exc:
                logger.warning("保存物品队列失败：%s", exc)

    return consume_item


def run_headless(account: str = "") -> int:
    """运行一次账号队列并返回退出码。"""
    handler = _attach_integration_log()
    try:
        return _run_headless(account)
    finally:
        root = getattr(handler, "_betterdf_root", logger)
        root.removeHandler(handler)
        handler.close()


def _run_headless(account: str) -> int:
    shown_account = mask_qq(account) if account.strip().isdigit() else (account or "*")
    # 先算真实队列数再写 RUN_START（count 不再硬编码 0）；
    # 配置读不出时 count 记 0，随后仍写 RUN_START + RUN_FAIL，
    # 保证 AutoMAS 靠日志推进判定不断线。
    store = Store()
    data = None
    accounts = None
    queue_count = 0
    try:
        data = store.load()
        accounts = select_accounts(data, account)
        if accounts:
            probe = AppData(accounts=list(accounts), settings=data.settings)
            queue_count = len(runnable_accounts(probe))
    except Exception:
        data = None
        accounts = None
        queue_count = 0
    logger.info(
        "[BetterDF] RUN_START account=%s count=%d", shown_account, queue_count
    )
    flush_logs()

    def fail(message: str, code: int = 2) -> int:
        logger.error("[BetterDF] RUN_FAIL %s", message)
        flush_logs()
        return code

    if not is_admin():
        return fail("需要管理员权限：请以管理员身份启动 AUTO-MAS 或 BetterDF")

    if data is None:
        data = store.load()
        accounts = select_accounts(data, account)
    if accounts is None:
        return fail(f"未找到账号：{shown_account}")
    if not accounts:
        return fail("数据目录里没有账号")

    launcher = (data.settings.launcher_path or "").strip()
    if not is_valid_launcher(launcher):
        found = find_launcher(launcher)
        if found:
            launcher = str(found)
            data.settings.launcher_path = launcher
            logger.info("启动器路径自动查找成功：%s", launcher)
        else:
            return fail("未设置游戏路径且自动查找未找到启动器（settings.launcher_path）")

    # 只运行本次选中的账号；未选中的账号保持原样，不写回配置。
    data.accounts = accounts
    data.settings.overlay_enabled = False
    if not runnable_accounts(data):
        return fail(f"没有启用的账号{('：' + shown_account) if account else ''}")

    # 启动自检：物品库缺失在登录前快速失败，不登录后才在特勤处报错重试。
    db_error = item_db_error()
    if db_error:
        return fail(db_error)

    craft_store = CraftStateStore(store.config_file.with_name("craft_state.json"))

    def on_event(level: str, message: str) -> None:
        # 成功/失败标记写进日志文件，AUTO-MAS 的 SuccessLog/ErrorLog 正则可直接匹配。
        if "账号完成" in message:
            logger.info("[BetterDF] ACCOUNT_OK %s", message)
        elif "账号失败" in message:
            logger.error("[BetterDF] ACCOUNT_FAIL %s", message)

    # 无界面模式：Windows 通知无 GUI 可发（跳过记日志），其余渠道照常。
    # 前置校验失败（管理员/账号不存在/未设路径/无启用账号/物品库）在进入
    # runner 前返回，不发通知——这类失败由 AutoMAS 自身推送，避免重复。
    notifier = NotificationService(data.settings.notifications)
    runner = AccountRunner(
        data,
        craft_store,
        launcher=launcher,
        on_event=on_event,
        item_provider=_item_provider(data),
        item_consumer=_item_consumer(data, store),
        notifier=notifier,
    )
    logger.info(
        "账号队列：可运行 %d 个（无界面模式，不显示日志遮罩）",
        len(runnable_accounts(data)),
    )
    flush_logs()
    heartbeat_stop = threading.Event()

    def _heartbeat() -> None:
        # 长等待（启动游戏、手动过验证码）期间保持日志推进，避免调度器误判超时。
        while not heartbeat_stop.wait(60.0):
            logger.info("[BetterDF] HEARTBEAT running")

    heartbeat = threading.Thread(target=_heartbeat, name="betterdf-heartbeat", daemon=True)
    heartbeat.start()
    try:
        # 结束通知在 runner.run() 返回前同步发送，此时心跳仍在跑，
        # 且早于下面的 RUN_DONE 标记，AutoMAS 不会误判超时/提前收尾。
        summary = runner.run()
    except Exception as exc:  # 线程/调度层异常也要让调度器拿到明确失败
        for line in account_result_lines(runner.account_results()):
            logger.info(line)
        logger.exception("[BetterDF] RUN_FAIL 运行异常：%s", exc)
        flush_logs()
        return 1
    finally:
        heartbeat_stop.set()
        heartbeat.join(timeout=1.0)

    ok = summary.failed == 0 and not summary.stopped
    # 逐账号明细必须在 RUN_DONE 之前写：AutoMAS 在同一批日志里先采集
    # 推送日志再判成功标记，顺序反了明细可能赶不上报告。
    for line in account_result_lines(runner.account_results()):
        logger.info(line)
    logger.info(
        "[BetterDF] RUN_DONE ok=%d fail=%d total=%d stopped=%s",
        summary.ok,
        summary.failed,
        summary.total,
        "yes" if summary.stopped else "no",
    )
    # 让调度器尽快读到最终结果；随后进程会正常退出。
    flush_logs()
    return 0 if ok else 1
