"""自动化任务引擎：多账号轮巡、视觉等待、键鼠执行与安全中断。"""

from __future__ import annotations

import copy
import subprocess
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import logging

from .constants import CAPTURE_DIR
from .controller import Controller, InputError
from .diagnostics.ocr import create_ocr_engine
from .events import EventBus
from .models import Account, AppSettings, TaskProfile, TaskStep
from .utils import human_duration, now_iso, safe_filename
from .vision import (
    CaptureResult,
    Match,
    Region,
    ScreenCapture,
    TemplateMatcher,
    VisionError,
    draw_matches,
    frame_to_rgb,
    save_frame,
)
from .windows import client_area, find_window, focus_window, foreground_window, is_foreground, virtual_screen_rect

logger = logging.getLogger("delta_ops")

STATE_IDLE = "idle"
STATE_RUNNING = "running"
STATE_PAUSED = "paused"
STATE_STOPPING = "stopping"


class EngineError(RuntimeError):
    pass


class StepError(RuntimeError):
    pass


class TaskAborted(RuntimeError):
    pass


@dataclass
class WindowContext:
    hwnd: int
    title: str
    area: Region


class AutomationEngine:
    def __init__(self, bus: EventBus, matcher: TemplateMatcher) -> None:
        self.bus = bus
        self.matcher = matcher
        self.capture = ScreenCapture()
        self._ocr = None
        self.capture_guard = None
        self.controller: Controller | None = None
        self.settings = AppSettings()
        self.accounts: list[Account] = []
        self.tasks: dict[str, TaskProfile] = {}
        self.selected_task_id = ""

        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        self._state = STATE_IDLE
        self._state_lock = threading.Lock()
        self._last_preview = 0.0
        self._hotkey_latched: dict[str, bool] = {"pause": False, "stop": False}
        self._session_started = 0.0
        self._session_actions = 0
        self._session_matches = 0
        self._session_done = 0
        self._session_failed = 0

    # ------------------------------------------------------------------ 控制
    @property
    def state(self) -> str:
        with self._state_lock:
            return self._state

    @property
    def is_running(self) -> bool:
        return self._thread is not None

    def _set_state(self, state: str, message: str = "") -> None:
        with self._state_lock:
            self._state = state
        self.bus.emit("state", {"state": state, "message": message})
        if message:
            logger.info(message)

    def start(
        self,
        accounts: list[Account],
        tasks: list[TaskProfile],
        settings: AppSettings,
        selected_task_id: str = "",
    ) -> None:
        if self.is_running:
            raise EngineError("引擎正在运行")
        if not accounts:
            raise EngineError("没有可运行的账号，请先在「账号管理」中启用账号")
        runnable = [copy.deepcopy(a) for a in accounts if a.enabled]
        if not runnable:
            raise EngineError("没有已启用的账号")
        if not tasks:
            raise EngineError("没有任务方案")
        self.accounts = runnable
        self.tasks = {t.id: copy.deepcopy(t) for t in tasks}
        self.settings = copy.deepcopy(settings)
        self.selected_task_id = selected_task_id
        for account in self.accounts:
            account.stats.roll_day()
        self._stop_event.clear()
        self._pause_event.clear()
        self._hotkey_latched = {"pause": False, "stop": False}
        self._session_started = time.perf_counter()
        self._session_actions = 0
        self._session_matches = 0
        self._session_done = 0
        self._session_failed = 0
        self._last_preview = 0.0
        self.controller = Controller(
            dry_run=self.settings.dry_run,
            jitter_px=self.settings.random_jitter_px,
        )
        self._thread = threading.Thread(target=self._run, name="delta-engine", daemon=True)
        logger.info(
            "启动巡检：账号 %d 个，任务方案 %d 个，模式=%s",
            len(runnable),
            len(tasks),
            "演练（不发送输入）" if self.settings.dry_run else "实机",
        )
        self._set_state(STATE_RUNNING, "")
        self._thread.start()

    def pause(self) -> None:
        if self.state != STATE_RUNNING:
            return
        self._pause_event.set()
        self._set_state(STATE_PAUSED, "已暂停，按继续或 F10 恢复")

    def resume(self) -> None:
        if self.state != STATE_PAUSED:
            return
        self._pause_event.clear()
        self._set_state(STATE_RUNNING, "已恢复运行")

    def toggle_pause(self) -> None:
        if self.state == STATE_RUNNING:
            self.pause()
        elif self.state == STATE_PAUSED:
            self.resume()

    def stop(self, reason: str = "用户停止") -> None:
        if not self.is_running:
            return
        self._stop_event.set()
        self._pause_event.clear()
        self._set_state(STATE_STOPPING, reason)

    def wait(self, timeout: float | None = None) -> bool:
        thread = self._thread
        if thread is None:
            return True
        thread.join(timeout)
        return not thread.is_alive()

    # ------------------------------------------------------------------ 主循环
    def _run(self) -> None:
        aborted = False
        try:
            total = len(self.accounts)
            for index, account in enumerate(self.accounts, start=1):
                if self._stop_event.is_set():
                    aborted = True
                    break
                if self._max_runtime_reached():
                    logger.warning("已达到本次最大运行时长，停止巡检")
                    break
                task = self.tasks.get(account.task_id) or self.tasks.get(self.selected_task_id)
                if task is None:
                    logger.error("[%s] 未绑定任务方案，已跳过", account.name)
                    self._mark_failed(account, 0)
                    continue
                if not self._account_has_time(account):
                    logger.warning("[%s] 已达今日时长上限，跳过", account.name)
                    continue
                logger.info("── 账号 %d/%d：%s ──", index, total, account.name)
                self.bus.emit(
                    "account",
                    {"id": account.id, "name": account.name, "index": index, "total": total},
                )
                try:
                    self._run_account(account, task)
                except TaskAborted:
                    aborted = True
                    self._update_stats(account, 0.0, success=None)
                    logger.warning("[%s] 已中止", account.name)
                    break
                except StepError as exc:
                    logger.error("[%s] %s", account.name, exc)
                    self._mark_failed(account, 0)
                except Exception as exc:  # 单账号异常不拖垮整个队列
                    logger.exception("[%s] 运行异常：%s", account.name, exc)
                    self._mark_failed(account, 0)
                if index < total and not self._stop_event.is_set():
                    if not self._sleep(self.settings.account_interval):
                        aborted = True
                        break
        finally:
            elapsed = time.perf_counter() - self._session_started
            if self.controller is not None:
                self._session_actions = self.controller.action_count
            self._emit_stats(0.0, finished=True, elapsed=elapsed, aborted=aborted)
            self._thread = None
            if aborted or self._stop_event.is_set():
                self._set_state(STATE_IDLE, "巡检已停止")
            else:
                self._set_state(STATE_IDLE, f"巡检结束，用时 {human_duration(elapsed)}")
            self.bus.emit("finished", {"aborted": aborted, "elapsed": elapsed})
            self.capture.close()

    def _run_account(self, account: Account, task: TaskProfile) -> None:
        started = time.perf_counter()
        ctx = self._prepare_window(account)
        active_steps = [s for s in task.steps if s.enabled]
        if not active_steps:
            raise StepError("任务方案没有启用的步骤")
        self.bus.emit(
            "task",
            {
                "name": task.name,
                "description": task.description,
                "steps": [{"label": s.display_label(), "action": s.action} for s in task.steps],
                "loops": task.loop_count,
            },
        )
        logger.info("任务方案：%s（%d 个启用步骤，循环 %d 次）", task.name, len(active_steps), task.loop_count)
        had_failure = False
        for loop_index in range(1, task.loop_count + 1):
            if self._stop_event.is_set():
                raise TaskAborted()
            logger.info("第 %d/%d 轮", loop_index, task.loop_count)
            for step_index, step in enumerate(task.steps):
                if self._stop_event.is_set():
                    raise TaskAborted()
                if not step.enabled:
                    self.bus.emit("step", {"index": step_index, "status": "skipped", "message": "未启用"})
                    continue
                self._wait_if_paused()
                if step.condition and not self._check_condition(step.condition, ctx):
                    message = "条件不满足，跳过"
                    self.bus.emit("step", {"index": step_index, "status": "skipped", "message": message})
                    logger.info("  → %s：%s", step.display_label(), message)
                    continue
                self.bus.emit(
                    "step",
                    {
                        "index": step_index,
                        "status": "running",
                        "message": "执行中",
                        "loop": loop_index,
                        "loops": task.loop_count,
                    },
                )
                logger.info("  → %s", step.display_label())
                try:
                    detail = self._execute_step(step, ctx)
                    self.bus.emit(
                        "step",
                        {"index": step_index, "status": "success", "message": detail, "loop": loop_index},
                    )
                except (TaskAborted, StepError):
                    raise
                except (VisionError, InputError, OSError) as exc:
                    self.bus.emit(
                        "step",
                        {"index": step_index, "status": "failed", "message": str(exc), "loop": loop_index},
                    )
                    logger.error("步骤失败：%s", exc)
                    if task.stop_on_error:
                        raise StepError(f"步骤「{step.display_label()}」失败：{exc}") from exc
                    had_failure = True
                except Exception as exc:
                    self.bus.emit(
                        "step",
                        {"index": step_index, "status": "failed", "message": str(exc), "loop": loop_index},
                    )
                    if task.stop_on_error:
                        raise StepError(f"步骤「{step.display_label()}」异常：{exc}") from exc
                    had_failure = True
                if not self._sleep(task.step_interval):
                    raise TaskAborted()
        elapsed = time.perf_counter() - started
        self._update_stats(account, elapsed, success=not had_failure)
        self._session_done += 1
        if had_failure:
            self._session_failed += 1
        self._emit_stats(elapsed)
        if had_failure:
            logger.warning("[%s] 本轮完成，但有步骤失败，用时 %s", account.name, human_duration(elapsed))
        else:
            logger.info("[%s] 本轮完成，用时 %s", account.name, human_duration(elapsed))

    def _prepare_window(self, account: Account) -> WindowContext:
        hwnd = 0
        title = ""
        query = account.window_title.strip()
        if query:
            info = find_window(query)
            if info is None and self.settings.auto_launch and account.launch_command.strip():
                logger.info("[%s] 未找到窗口，执行启动命令", account.name)
                try:
                    subprocess.Popen(account.launch_command, shell=True, cwd=str(Path.cwd()))
                except OSError as exc:
                    raise StepError(f"启动游戏失败：{exc}") from exc
                deadline = time.time() + 45
                while time.time() < deadline and not self._stop_event.is_set():
                    if not self._sleep(1.0):
                        raise TaskAborted()
                    info = find_window(query)
                    if info is not None:
                        break
            if info is None:
                raise StepError(f"未找到窗口：{query}（请检查窗口标题或启动游戏）")
            hwnd, title = info.hwnd, info.title
            area = client_area(hwnd)
            if area is None:
                raise StepError(f"无法读取窗口区域：{title}")
            if not focus_window(hwnd):
                raise StepError(f"无法激活窗口：{title}")
            foreground = foreground_window()
            if self.settings.window_only and (foreground is None or foreground.hwnd != hwnd):
                raise StepError("游戏窗口不在前台，已阻止输入")
            logger.info("目标窗口：%s（客户区 %dx%d）", title, area.width, area.height)
            region = Region(area.x, area.y, area.width, area.height)
        else:
            x, y, w, h = virtual_screen_rect()
            if w <= 0 or h <= 0:
                raise StepError("无法获取屏幕尺寸")
            region = Region(x, y, w, h)
            logger.warning("账号未配置窗口标题，将对当前屏幕执行识别（窗口在前台时更安全）")
        return WindowContext(hwnd=hwnd, title=title, area=region)

    # ------------------------------------------------------------------ 步骤
    def _execute_step(self, step: TaskStep, ctx: WindowContext) -> str:
        params = step.normalized_params()
        action = step.action
        controller = self._controller()

        if action == "focus_game":
            if not ctx.hwnd:
                return "未配置窗口，保持当前屏幕"
            if not focus_window(ctx.hwnd):
                raise StepError("无法激活游戏窗口")
            return f"已激活 {ctx.title}"

        if action == "wait":
            seconds = max(0.0, float(params.get("seconds", 0.0)))
            if not self._sleep(seconds):
                raise TaskAborted()
            return f"等待 {seconds:g} 秒"

        if action in {"key", "hotkey", "click", "move", "drag", "type"}:
            self._ensure_input_allowed(ctx)

        if action == "key":
            key = str(params.get("key", ""))
            presses = max(1, int(params.get("presses", 1)))
            controller.press(key, presses, float(params.get("interval", 0.08)))
            return f"按键 {key} × {presses}"

        if action == "hotkey":
            keys = str(params.get("keys", ""))
            if not keys:
                raise StepError("组合键为空")
            controller.hotkey(keys)
            return f"组合键 {keys}"

        if action == "click":
            x, y = self._resolve_point(params.get("x"), params.get("y"), ctx)
            button = str(params.get("button", "left"))
            clicks = max(1, int(params.get("clicks", 1)))
            controller.click_at(x, y, button, clicks, float(params.get("interval", 0.1)), 0.1, jitter=False)
            return f"点击 ({x}, {y})"

        if action == "move":
            x, y = self._resolve_point(params.get("x"), params.get("y"), ctx)
            controller.move_to(x, y, float(params.get("duration", 0.15)))
            return f"移动至 ({x}, {y})"

        if action == "drag":
            x1, y1 = self._resolve_point(params.get("x1"), params.get("y1"), ctx)
            x2, y2 = self._resolve_point(params.get("x2"), params.get("y2"), ctx)
            controller.drag(x1, y1, x2, y2, float(params.get("duration", 0.3)))
            return f"拖拽 ({x1}, {y1}) → ({x2}, {y2})"

        if action == "type":
            text = str(params.get("text", ""))
            controller.type_text(text, float(params.get("interval", 0.02)))
            return f"输入 {len(text)} 个字符"

        if action == "screenshot":
            prefix = safe_filename(str(params.get("prefix", "capture")), "capture")
            result = self._capture(ctx.area)
            path = CAPTURE_DIR / f"{prefix}_{datetime.now():%Y%m%d_%H%M%S_%f}.png"
            save_frame(result.frame, path)
            self._publish_preview(result, [], ctx)
            return f"已保存 {path.name}"

        if action in {"template_wait", "template_click", "template_key"}:
            template = str(params.get("template", "")).strip()
            if not template:
                raise StepError("未选择模板图片")
            match, result = self._wait_template(
                template,
                float(params.get("threshold", 0.86)),
                float(params.get("timeout", 10.0)),
                ctx,
                label=template,
            )
            if match is None:
                required = bool(params.get("required", True))
                message = f"超时未识别到模板：{template}"
                if required:
                    raise StepError(message)
                logger.warning(message + "（按配置继续）")
                return message + "（已跳过）"
            self._session_matches += 1
            logger.info("    匹配成功：%s，相似度 %.3f", template, match.score)
            if action == "template_wait":
                return f"识别到 {template}（相似度 {match.score:.2f}）"
            if action == "template_key":
                key = str(params.get("key", "f"))
                self._ensure_input_allowed(ctx)
                controller.press(key)
                return f"识别 {template} 后按键 {key}（{match.score:.2f}）"
            offset_x = int(params.get("offset_x", 0))
            offset_y = int(params.get("offset_y", 0))
            point_x = result.region.left + match.center[0] + offset_x
            point_y = result.region.top + match.center[1] + offset_y
            self._ensure_input_allowed(ctx)
            controller.click_at(
                point_x,
                point_y,
                str(params.get("button", "left")),
                1,
                0.1,
                0.12,
                jitter=True,
            )
            return f"识别并点击 {template}（{match.score:.2f}）→ ({point_x}, {point_y})"

        raise StepError(f"不支持的动作：{action}")

    def _resolve_point(self, x_value: Any, y_value: Any, ctx: WindowContext) -> tuple[int, int]:
        x = int(x_value)
        y = int(y_value)
        if x < 0:
            x = ctx.area.width // 2
        if y < 0:
            y = ctx.area.height // 2
        if x >= ctx.area.width or y >= ctx.area.height:
            raise StepError(f"坐标超出窗口范围：({x}, {y}) / {ctx.area.width}×{ctx.area.height}")
        return ctx.area.left + x, ctx.area.top + y

    def _wait_template(
        self,
        template: str,
        threshold: float,
        timeout: float,
        ctx: WindowContext,
        label: str = "",
    ) -> tuple[Match | None, CaptureResult]:
        if not (0.0 < threshold <= 1.0):
            raise StepError("相似度阈值需在 0 到 1 之间")
        deadline = time.time() + max(0.1, timeout)
        last_report = 0.0
        attempt = 0
        while True:
            if self._stop_event.is_set():
                raise TaskAborted()
            self._wait_if_paused()
            attempt += 1
            result = self._capture(ctx.area)
            match = self.matcher.match(result.frame, template, threshold=threshold)
            self._publish_preview(result, [(match, label or template)] if match else [], ctx)
            if match is not None:
                return match, result
            now = time.time()
            if now >= deadline:
                return None, result
            if now - last_report > 2.0:
                logger.info("    等待模板「%s」… 剩余 %.1fs", template, max(0.0, deadline - now))
                last_report = now
            if not self._sleep(0.3):
                raise TaskAborted()
            if attempt > 120 and timeout > 45:
                # 长等待时降低截图频率，避免持续占用 GPU/CPU
                if not self._sleep(0.2):
                    raise TaskAborted()

    def _check_condition(self, condition: dict[str, Any], ctx: WindowContext) -> bool:
        """检查步骤条件：图片模板或屏幕文字，超时后返回 False。"""
        kind = str(condition.get("type", "template")).lower()
        timeout = max(0.0, float(condition.get("timeout", 0.0)))
        threshold = float(condition.get("threshold", 0.86))
        template = str(condition.get("template", "")).strip()
        text = str(condition.get("text", "")).strip()
        negate = bool(condition.get("negate", False))
        if kind == "template" and not template:
            return True
        if kind == "text" and not text:
            return True
        if kind not in {"template", "text"}:
            raise StepError(f"未知的步骤条件类型：{kind}")
        deadline = time.monotonic() + timeout
        while True:
            result = self._capture(ctx.area)
            if kind == "template":
                match = self.matcher.match(result.frame, template, threshold=threshold)
                self._publish_preview(result, [(match, template)] if match else [], ctx)
                hit = match is not None
            else:
                if self._ocr is None:
                    self._ocr = create_ocr_engine(True)
                if not self._ocr.available:
                    raise StepError(self._ocr.error or "OCR 不可用")
                hit = any(text in block.text for block in self._ocr.read(result.frame))
            if hit != negate:
                return True
            if time.monotonic() >= deadline:
                return False
            if not self._sleep(0.25):
                raise TaskAborted()

    def _ensure_input_allowed(self, ctx: WindowContext) -> None:
        if not ctx.hwnd:
            return
        if is_foreground(ctx.hwnd):
            return
        logger.warning("目标窗口不在前台，尝试重新激活")
        if focus_window(ctx.hwnd) and is_foreground(ctx.hwnd):
            return
        if self.settings.window_only:
            raise StepError("目标窗口不在前台，已阻止键鼠输入")

    # ------------------------------------------------------------------ 辅助
    def _capture(self, region: Region) -> CaptureResult:
        guard = self.capture_guard
        if guard is not None:
            guard.hide()
        try:
            return self.capture.capture(region)
        finally:
            if guard is not None:
                guard.show()

    def _controller(self) -> Controller:
        if self.controller is None:
            raise EngineError("控制器未初始化")
        return self.controller

    def _sleep(self, seconds: float) -> bool:
        """可中断休眠；同时处理 F10 暂停 / F12 停止。"""
        end = time.perf_counter() + max(0.0, seconds)
        while time.perf_counter() < end:
            if self._stop_event.is_set():
                return False
            self._poll_hotkeys()
            if self._pause_event.is_set():
                self._set_state(STATE_PAUSED, "")
                while self._pause_event.is_set() and not self._stop_event.is_set():
                    self._poll_hotkeys()
                    time.sleep(0.05)
                if self._stop_event.is_set():
                    return False
                self._set_state(STATE_RUNNING, "")
            time.sleep(min(0.04, max(0.0, end - time.perf_counter())))
        return not self._stop_event.is_set()

    def _wait_if_paused(self) -> None:
        if self._pause_event.is_set():
            self._set_state(STATE_PAUSED, "")
            while self._pause_event.is_set() and not self._stop_event.is_set():
                self._poll_hotkeys()
                time.sleep(0.05)
            if self._stop_event.is_set():
                raise TaskAborted()
            self._set_state(STATE_RUNNING, "")

    def _poll_hotkeys(self) -> None:
        if self.controller is None:
            return
        try:
            stop, pause = self.controller.failsafe_pressed(
                self.settings.stop_hotkey, self.settings.pause_hotkey
            )
        except Exception:
            return
        if stop and not self._hotkey_latched["stop"]:
            self._hotkey_latched["stop"] = True
            logger.warning("检测到紧急停止热键 %s", self.settings.stop_hotkey)
            self._stop_event.set()
            self._pause_event.clear()
            return
        if not stop:
            self._hotkey_latched["stop"] = False
        if pause and not self._hotkey_latched["pause"]:
            self._hotkey_latched["pause"] = True
            if self._pause_event.is_set():
                self._pause_event.clear()
                self._set_state(STATE_RUNNING, "热键恢复运行")
            else:
                self._pause_event.set()
                self._set_state(STATE_PAUSED, "热键暂停")
        if not pause:
            self._hotkey_latched["pause"] = False

    def _publish_preview(self, result: CaptureResult, matches: list[tuple[Match, str]], ctx: WindowContext) -> None:
        if not self.settings.preview_enabled:
            return
        now = time.time()
        if now - self._last_preview < 0.2:
            return
        self._last_preview = now
        try:
            canvas = draw_matches(result.frame, matches, max_width=760)
            rgb = frame_to_rgb(canvas)
            self.bus.emit(
                "preview",
                {
                    "image": rgb,
                    "region": result.region.to_dict(),
                    "capture_size": [result.width, result.height],
                    "matches": [m.score for m, _ in matches],
                },
            )
        except Exception:
            pass

    def _account_has_time(self, account: Account) -> bool:
        if account.daily_limit_minutes <= 0:
            return True
        account.stats.roll_day()
        return account.stats.today_seconds < account.daily_limit_minutes * 60

    def _max_runtime_reached(self) -> bool:
        if self.settings.max_runtime_minutes <= 0:
            return False
        return (time.perf_counter() - self._session_started) >= self.settings.max_runtime_minutes * 60

    def _update_stats(self, account: Account, seconds: float, success: bool | None) -> None:
        account.stats.runs += 1
        if success is True:
            account.stats.successes += 1
        elif success is False:
            account.stats.failures += 1
        account.stats.total_seconds += max(0.0, seconds)
        account.stats.today_seconds += max(0.0, seconds)
        account.stats.last_run = now_iso()
        self.bus.emit("account_stats", {"id": account.id, "stats": account.stats.to_dict()})

    def _mark_failed(self, account: Account, seconds: float) -> None:
        self._update_stats(account, seconds, success=False)
        self._session_failed += 1
        self._emit_stats(seconds)

    def _emit_stats(self, account_seconds: float, finished: bool = False, elapsed: float = 0.0, aborted: bool = False) -> None:
        if self.controller is not None:
            self._session_actions = self.controller.action_count
        total_elapsed = elapsed or (time.perf_counter() - self._session_started if self._session_started else 0.0)
        self.bus.emit(
            "stats",
            {
                "elapsed": total_elapsed,
                "actions": self._session_actions,
                "matches": self._session_matches,
                "done": self._session_done,
                "failed": self._session_failed,
                "finished": finished,
                "aborted": aborted,
            },
        )


def account_status_text(account: Account) -> str:
    account.stats.roll_day()
    if not account.enabled:
        return "已停用"
    if account.daily_limit_minutes > 0:
        remaining = max(0, account.daily_limit_minutes * 60 - account.stats.today_seconds)
        if remaining <= 0:
            return "今日已达上限"
    return "就绪"
