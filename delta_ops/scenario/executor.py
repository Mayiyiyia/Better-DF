"""线性脚本执行器（登录/导航所需动作）。

只做常规截图/OCR/键鼠输入；不读取内存、不注入、不保存密码。
"""

from __future__ import annotations

import csv
import logging
import os
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from ..clipboard import clear as clear_clipboard
from ..clipboard import set_text as set_clipboard_text
from ..action_guard import clamp, clamp_point, frame_is_fresh
from ..constants import OCR_INTERVAL
from ..controller import Controller
from ..diagnostics.ocr import create_ocr_engine
from ..login_vision import detect_input_boxes, mask_login_credentials
from ..run_control import RunControl, RunStopped
from ..vision import Region, ScreenCapture, TemplateMatcher, save_frame
from ..windows import (
    client_area,
    find_window,
    focus_window,
    is_foreground,
    list_windows,
)
from .loader import load_yaml_file
from .models import RunContext, ScenarioBundle, ScriptStep


logger = logging.getLogger(__name__)


def _process_ids(name: str) -> list[int]:
    """按镜像名查找进程 PID（tasklist 输出可能是本地化文本，按 CSV 解析最稳）。"""
    try:
        completed = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {name}", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except OSError:
        return []
    ids: list[int] = []
    for line in (completed.stdout or "").splitlines():
        try:
            row = next(csv.reader([line]))
        except (csv.Error, StopIteration):
            continue
        if len(row) >= 2 and row[0].lower() == name.lower():
            try:
                ids.append(int(row[1]))
            except ValueError:
                continue
    return ids


class ScriptExecutionError(RuntimeError):
    pass


@dataclass
class StepOutcome:
    step_id: str
    action: str
    status: str
    detail: str = ""
    screenshot: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "step_id": self.step_id,
            "action": self.action,
            "status": self.status,
            "detail": self.detail,
            "screenshot": self.screenshot,
        }


@dataclass
class ScriptRunResult:
    ok: bool
    script_id: str
    outcomes: list[StepOutcome] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def summary(self) -> str:
        lines = [f"{self.script_id}: {'OK' if self.ok else 'FAILED'}"]
        for outcome in self.outcomes:
            lines.append(f"  [{outcome.status}] {outcome.step_id} {outcome.action} {outcome.detail}".rstrip())
        for error in self.errors:
            lines.append(f"  [ERROR] {error}")
        return "\n".join(lines)


@dataclass(frozen=True)
class ProfileRect:
    x: float
    y: float
    width: float
    height: float

    def to_region(self, area: Region) -> Region:
        return Region(
            left=area.left + int(round(self.x * area.width)),
            top=area.top + int(round(self.y * area.height)),
            width=max(1, int(round(self.width * area.width))),
            height=max(1, int(round(self.height * area.height))),
        )


def password_ink_ratio(frame: np.ndarray) -> float:
    """密码框内深色像素比例；只判断“有内容”，不识别内容。"""
    if frame is None or frame.size == 0:
        return 0.0
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return float((gray < 110).mean())


class ScriptExecutor:
    def __init__(
        self,
        bundle: ScenarioBundle,
        templates_dir: Path | str,
        profile_path: Path | str,
        *,
        dry_run: bool = False,
        control: RunControl | None = None,
        ocr=None,
    ) -> None:
        self.bundle = bundle
        self.templates_dir = Path(templates_dir)
        self.matcher = TemplateMatcher(self.templates_dir)
        self.profiles = load_yaml_file(Path(profile_path)) or {}
        self.capture = ScreenCapture()
        self.controller = Controller(dry_run=dry_run, jitter_px=0 if dry_run else 1)
        self.dry_run = dry_run
        self.control = control or RunControl()
        self.window_hwnd = 0
        self.window_area: Region | None = None
        self.window_class = str(self.profiles.get("window", {}).get("class_name", ""))
        self.window_title = str(self.profiles.get("window", {}).get("title", "三角洲行动"))
        self.last_frame: np.ndarray | None = None
        self.last_capture_at: float = 0.0
        self.last_gray = None
        self._ocr = ocr

    def _wait(self, seconds: float) -> None:
        self.control.wait(seconds)

    # ---------------------------------------------------------------- windows
    def _find_window(self, title: str = "", class_name: str = ""):
        title = title or self.window_title
        class_name = class_name or ""
        if class_name:
            for item in list_windows():
                if item.class_name == class_name and (not title or title in item.title):
                    return item
            return None
        return find_window(title)

    def _window(self, title: str = "", class_name: str = "", timeout: float = 0.0):
        deadline = time.monotonic() + max(0.0, timeout)
        while True:
            item = self._find_window(title, class_name)
            if item is not None:
                area = client_area(item.hwnd)
                if area is not None:
                    self.window_hwnd = item.hwnd
                    self.window_area = Region(area.x, area.y, area.width, area.height)
                    self.window_title = item.title
                    self.capture.window_hwnd = item.hwnd
                    return item, self.window_area
            if time.monotonic() >= deadline:
                raise ScriptExecutionError(f"未找到窗口: title={title or self.window_title!r} class={class_name!r}")
            self._wait(0.4)

    def _activate(self, title: str = "", class_name: str = "") -> None:
        item, _area = self._window(title, class_name)
        if self.dry_run:
            return
        if not is_foreground(item.hwnd):
            focus_window(item.hwnd, settle=0.3)
        if not is_foreground(item.hwnd):
            raise ScriptExecutionError("目标窗口未在前台；为避免误点，已停止")
        self._wait(0.15)

    def _capture(self) -> np.ndarray:
        if self.window_area is None:
            self._window()
        assert self.window_area is not None
        result = self.capture.capture(self.window_area)
        self.last_frame = result.frame
        self.last_capture_at = result.timestamp  # 单调钟帧龄基准
        self.last_gray = result.gray  # 一帧只转一次灰度，模板匹配复用
        return result.frame

    # ---------------------------------------------------------------- helpers
    def _region_crop(self, region: Region) -> np.ndarray:
        frame = self._capture()
        assert self.window_area is not None
        x = max(0, region.left - self.window_area.left)
        y = max(0, region.top - self.window_area.top)
        return frame[y : y + region.height, x : x + region.width]

    def _detect_input_box(self, index: int, timeout: float = 4.0) -> Region | None:
        """在启动器右侧找浅色输入框：index 0=QQ，1=密码。

        与 state_machine 共用 login_vision.detect_input_boxes
        （多阈值 170→160→150 回退）；失败时轮询重试数秒，
        动态亮背景/页面未稳时一帧 0 候选不直接判死。
        """
        deadline = time.monotonic() + max(0.0, timeout)
        candidates: list[tuple[int, int, int, int]] = []
        while True:
            frame = self._capture()
            if self.window_area is None:
                return None
            candidates = detect_input_boxes(frame)
            if index < len(candidates):
                break
            if time.monotonic() >= deadline:
                logger.warning(
                    "启动器输入框检测失败：%.0f 秒轮询后找到 %d 个候选",
                    timeout, len(candidates),
                )
                return None
            self._wait(0.3)
        x, y, cw, ch = candidates[index]
        region = Region(
            self.window_area.left + x,
            self.window_area.top + y,
            cw,
            ch,
        )
        logger.info(
            "启动器输入框[%d]：相对(%d,%d,%d,%d) 绝对(%d,%d,%d,%d)",
            index, x, y, cw, ch, region.left, region.top, region.width, region.height,
        )
        return region

    def _caret_visible(self, region: Region) -> bool:
        """输入框最左侧是否有一条闪烁的竖向光标。"""
        try:
            crop = self._region_crop(region)
            if crop is None or crop.size == 0:
                return False
            gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
            height, width = gray.shape[:2]
            if width < 8 or height < 8:
                return False
            # 只看框内左侧一小条，避开边框。
            x0 = max(2, width // 20)
            x1 = min(width, max(x0 + 4, min(18, width // 6)))
            strip = gray[int(height * 0.2) : int(height * 0.8), x0:x1]
            if strip.size == 0:
                return False
            background = float(np.median(strip))
            contrast = np.abs(strip.astype("int16") - int(background)) > 40
            column = contrast.sum(axis=0)
            return bool((column > strip.shape[0] * 0.5).any())
        except Exception:
            return False

    def _ensure_caret(self, region: Region) -> bool:
        """等光标；没有就单击输入框左侧，再等光标。"""
        for _ in range(3):
            if self._caret_visible(region):
                return True
            self._wait(0.2)
        logger.info("输入框左侧没有光标，单击输入框左侧重新聚焦")
        x = region.left + max(8, region.width // 20)
        y = region.top + region.height // 2
        self.controller.click_at(x, y)
        self._wait(0.6)
        for _ in range(4):
            if self._caret_visible(region):
                return True
            self._wait(0.25)
        logger.warning("输入框仍未检测到光标，继续尝试输入（OCR 会校验结果）")
        return False

    def _save_login_diagnostics(self, before: np.ndarray | None, region: Region | None) -> None:
        """输入失败时保存现场，方便按真实画面校准。"""
        root = Path(self.templates_dir).parent.parent / "captures"
        stamp = int(time.time())
        try:
            root.mkdir(parents=True, exist_ok=True)
            # 无条件遮挡 QQ/密码区域；QQ 输入框裁剪图整块涂黑，
            # 只保留尺寸信息，QQ 明文不进诊断截图。
            if self.last_frame is not None:
                save_frame(
                    mask_login_credentials(
                        self.last_frame, detect_input_boxes(self.last_frame)
                    ),
                    root / f"login_input_failed_{stamp}.png",
                )
            if before is not None:
                save_frame(np.zeros_like(before), root / f"login_qq_before_{stamp}.png")
            if region is not None:
                crop = self._region_crop(region)
                save_frame(np.zeros_like(crop), root / f"login_qq_after_{stamp}.png")
            logger.error("登录输入诊断截图已保存（QQ/密码区域已遮挡）：%s", root)
        except Exception as exc:
            logger.warning("保存登录输入诊断截图失败：%s", exc)

    def _move_mouse_away(self, region: Region) -> None:
        """OCR 校验前把鼠标移开输入框，避免指针遮挡 QQ 数字。"""
        if self.dry_run or self.window_area is None:
            return
        # 移到输入框左侧外（窗口左缘内 12px 兜底），不遮挡数字。
        x = max(self.window_area.left + 12, region.left - 60)
        y = region.top + region.height // 2
        try:
            self.controller.move_to(x, y)
            logger.info("校验前已将鼠标移开输入框（%d,%d），避免遮挡 QQ 数字", x, y)
        except Exception as exc:
            logger.warning("移开鼠标失败，继续校验：%s", exc)

    @staticmethod
    def _digits(text: str) -> str:
        return "".join(char for char in str(text) if char.isdigit())

    def _region_contains_text(
        self,
        region: Region,
        expected: str,
        timeout: float = 2.0,
        before: np.ndarray | None = None,
    ) -> bool:
        """OCR 校验输入框；OCR 读不出时用“输入前后像素变化”兜底。"""
        wanted = self._digits(expected)
        if not wanted:
            return True
        if before is not None:
            try:
                prior = self._digits(
                    " ".join(block.text for block in self._ocr_engine().read(before))
                )
                if wanted in prior:
                    logger.info("输入框原本就是目标 QQ（已校验），无需再写入")
                    return True
            except Exception:
                pass
        deadline = time.monotonic() + max(0.2, timeout)
        while True:
            try:
                current = self._region_crop(region)
                blocks = self._ocr_engine().read(current)
                recognized = self._digits(" ".join(block.text for block in blocks))
                if wanted in recognized:
                    return True
                logger.debug("输入框 OCR 校验未通过（内容已打码，不记录原文）")
            except Exception as exc:
                logger.warning("输入框校验 OCR 失败：%s", exc)
            if time.monotonic() >= deadline:
                return False
            self._wait(0.25)

    def _region(self, name: str) -> Region:
        if self.window_area is None:
            self._window()
        assert self.window_area is not None
        node: Any = self.profiles
        for part in name.split("."):
            if not isinstance(node, dict) or part not in node:
                raise ScriptExecutionError(f"区域配置不存在: {name}")
            node = node[part]
        if not isinstance(node, (list, tuple)) or len(node) != 4:
            raise ScriptExecutionError(f"区域配置格式错误: {name}")
        return ProfileRect(*[float(v) for v in node]).to_region(self.window_area)

    def _timeout(self, step: ScriptStep, context: RunContext, default: float) -> float:
        value = step.timeout if step.timeout is not None else step.params.get("timeout", default)
        value = context.resolve(value)
        try:
            return min(600.0, max(0.1, float(value)))  # 超时上限防 YAML 写错无限等
        except (TypeError, ValueError):
            return default

    def _condition(self, expression: str, context: RunContext) -> bool:
        if not expression:
            return True
        value = context.resolve(expression)
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().lower() not in {"", "false", "0", "no", "off"}
        return bool(value)

    def _save_debug(self, tag: str) -> str:
        if self.last_frame is None:
            return ""
        root = Path(self.templates_dir).parent.parent / "captures"
        path = root / f"p3_{tag}_{int(time.time())}.png"
        try:
            # 调试/错误截图可能拍到登录页：无条件遮挡 QQ/密码区域。
            save_frame(
                mask_login_credentials(
                    self.last_frame, detect_input_boxes(self.last_frame)
                ),
                path,
            )
            return str(path)
        except Exception:
            return ""

    def _ocr_engine(self):
        if self._ocr is None:
            self._ocr = create_ocr_engine(True)
        if not self._ocr.available:
            raise ScriptExecutionError(self._ocr.error or "OCR 不可用")
        return self._ocr

    def _wait_text(self, text: str, timeout: float, context: RunContext, optional: bool = False):
        if self.dry_run:
            return None
        deadline = time.monotonic() + timeout
        engine = self._ocr_engine()
        while True:
            round_started = time.monotonic()
            frame = self._capture()
            blocks = engine.read(frame)
            for block in blocks:
                if text in block.text:
                    return block
            if time.monotonic() >= deadline:
                if optional:
                    return None
                raise ScriptExecutionError(f"等待文字超时: {text}")
            # 定周期轮询：OCR 耗时计入轮次，不再额外固定 sleep 漂移。
            self.control.wait_round_time(round_started, OCR_INTERVAL)

    def _match(self, template: str, timeout: float, threshold: float, optional: bool = False):
        if self.dry_run:
            return None
        threshold = clamp(threshold, 0.0, 1.0)
        try:
            self.matcher.load_template(template)  # 缺失立即报错，不静默等超时
        except Exception as exc:
            raise ScriptExecutionError(f"模板不可用: {template}（{exc}）") from exc
        deadline = time.monotonic() + timeout
        while True:
            round_started = time.monotonic()
            frame = self._capture()
            match = self.matcher.match(
                frame, template, threshold=threshold,
                scales=(1.0, 1.01, 0.99), gray_frame=getattr(self, "last_gray", None),
            )
            if match is not None:
                logger.debug("模板命中：%s 得分=%.3f 阈值=%.2f", template, match.score, threshold)
                return match
            if time.monotonic() >= deadline:
                if optional:
                    return None
                try:
                    best = self.matcher.best_score(frame, template, scales=(1.0, 1.01, 0.99))
                except Exception:
                    best = 0.0
                raise ScriptExecutionError(
                    f"等待模板超时: {template}（最高分 {best:.3f} < 阈值 {threshold:.2f}）"
                )
            self.control.wait_round_time(round_started, 0.35)

    # ---------------------------------------------------------------- actions
    def _run_step(self, step: ScriptStep, context: RunContext) -> StepOutcome:
        params = context.resolve(step.params)
        action = step.action

        if action == "log":
            print(str(params.get("message", "")))
            return StepOutcome(step.id, action, "ok", str(params.get("message", "")))

        if action == "wait":
            seconds = float(params.get("seconds", 1.0))
            if not self.dry_run:
                self._wait(max(0.0, seconds))
            return StepOutcome(step.id, action, "ok", f"{seconds}s")

        if action == "launch":
            path = str(params.get("path", ""))
            if not path or not Path(path).exists():
                raise ScriptExecutionError(f"启动路径不存在: {path}")
            if not self.dry_run:
                try:
                    os.startfile(path)
                    logger.info("启动命令已发出：%s", path)
                except OSError as exc:
                    raise ScriptExecutionError(f"启动失败: {path}: {exc}") from exc
            wait_window = str(params.get("wait_window", ""))
            if wait_window:
                try:
                    self._window(wait_window, "", self._timeout(step, context, 60))
                except ScriptExecutionError:
                    target_name = Path(path).name
                    ids = _process_ids(target_name)
                    state = f"仍在运行（pid={ids[0]}）" if ids else "未启动或已退出"
                    raise ScriptExecutionError(f"未找到窗口 {wait_window!r}；启动器{state}") from None
            return StepOutcome(step.id, action, "ok", path)

        if action == "close_process":
            name = str(params.get("name", ""))
            if not name:
                raise ScriptExecutionError("close_process 缺少 name")
            if not self.dry_run:
                completed = subprocess.run(
                    ["taskkill", "/F", "/T", "/IM", name],
                    capture_output=True,
                    text=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                error_text = ""
                if completed.returncode not in (0, 128):
                    error_text = completed.stderr.strip() or completed.stdout.strip()
                    logger.warning(
                        "关闭进程 %s 返回 %s：%s；等待进程退出",
                        name,
                        completed.returncode,
                        error_text,
                    )
                # taskkill 返回后进程可能仍在退出；等它真正消失，避免马上重启造成崩溃。
                deadline = time.monotonic() + max(1.0, self._timeout(step, context, 5.0))
                while time.monotonic() < deadline:
                    if not _process_ids(name):
                        break
                    self._wait(0.5)
                if _process_ids(name):
                    raise ScriptExecutionError(
                        f"关闭进程失败: {name}: {error_text or '进程仍在运行'}"
                    )
                if error_text:
                    logger.info("关闭进程 %s：进程已不存在，忽略 taskkill 错误", name)
            return StepOutcome(step.id, action, "ok", name)

        if action == "wait_window":
            title = str(params.get("title", ""))
            class_name = str(params.get("class", ""))
            self._window(title, class_name, self._timeout(step, context, 60))
            return StepOutcome(step.id, action, "ok", f"{title}/{class_name}")

        if action == "focus_window":
            title = str(params.get("title", ""))
            class_name = str(params.get("class", ""))
            self._activate(title, class_name)
            return StepOutcome(step.id, action, "ok", f"{title}/{class_name}")

        if action == "click":
            region_name = str(params.get("region", ""))
            if region_name:
                region = self._region(region_name)
                x, y = region.left + region.width // 2, region.top + region.height // 2
            else:
                assert self.window_area is not None
                x = self.window_area.left + int(params.get("x", 0))
                y = self.window_area.top + int(params.get("y", 0))
            if not self.dry_run:
                self._activate()
                assert self.window_area is not None
                cx, cy = clamp_point(
                    x - self.window_area.left, y - self.window_area.top,
                    self.window_area.width, self.window_area.height,
                )
                x, y = self.window_area.left + cx, self.window_area.top + cy
                self.controller.click_at(x, y)
            return StepOutcome(step.id, action, "ok", f"{x},{y}")

        if action == "type_text":
            text = str(params.get("text", ""))
            region_name = str(params.get("region", ""))
            region = None
            detect = str(params.get("detect", ""))
            if detect:
                region = self._detect_input_box(0 if detect == "qq_box" else 1)
                if region is None:
                    raise ScriptExecutionError("自动检测 QQ 输入框失败，停止输入（不盲点固定坐标）")
            elif region_name:
                region = self._region(region_name)
            if region is not None:
                x, y = region.left + region.width // 2, region.top + region.height // 2
            else:
                template = str(params.get("target", ""))
                match = self._match(template, self._timeout(step, context, 10), 0.8)
                if match is None:
                    raise ScriptExecutionError("type_text 找不到输入框")
                assert self.window_area is not None
                x = self.window_area.left + match.center[0]
                y = self.window_area.top + match.center[1]
            if not self.dry_run:
                self._activate()
                clicks = 2 if params.get("double_click") else 1
                self.controller.click_at(x, y, clicks=clicks, interval=0.16)
                self._wait(0.15)
                before = (
                    self._region_crop(region)
                    if region is not None and params.get("verify")
                    else None
                )
                if params.get("clear", True):
                    # 双击已经选中原内容时，直接 Delete；否则 Ctrl+A 全选。
                    if clicks < 2:
                        self.controller.hotkey(["ctrl", "a"])
                    self.controller.press("delete")
                    self._wait(0.1)

                if params.get("caret_check") and region is not None:
                    self._ensure_caret(region)
                    # 第一次点击若没聚焦，旧 QQ 可能还在；再清一次再输入。
                    self.controller.hotkey(["ctrl", "a"])
                    self.controller.press("delete")
                    self._wait(0.1)

                use_paste = bool(params.get("paste"))
                interval = float(params.get("interval", 0.08))
                verify = bool(params.get("verify")) and region is not None
                # 用户决定：不轮换输入法，同一输入方式失败重试共 2 次，
                # 仍失败该账号任务失败、继续下一个号（runner 处理跳号）。
                max_attempts = 2 if verify else 1
                ok = not verify
                for attempt in range(1, max_attempts + 1):
                    if attempt > 1:
                        logger.warning(
                            "QQ 校验未通过，第 %d/%d 次重试输入", attempt, max_attempts
                        )
                        self.controller.hotkey(["ctrl", "a"])
                        self.controller.press("delete")
                        self._wait(0.1)
                    if use_paste and set_clipboard_text(text):
                        logger.info(
                            "输入 QQ（第 %d/%d 次）：粘贴 %d 个字符",
                            attempt, max_attempts, len(text),
                        )
                        self.controller.hotkey(["ctrl", "v"])
                        self._wait(0.35)
                    else:
                        logger.info(
                            "输入 QQ（第 %d/%d 次）：键盘键入 %d 个字符",
                            attempt, max_attempts, len(text),
                        )
                        self.controller.type_text(text, interval=interval)
                        self._wait(0.25)
                    if not verify:
                        break
                    assert region is not None
                    self._move_mouse_away(region)
                    logger.info("OCR 校验 QQ 数字（第 %d/%d 次）", attempt, max_attempts)
                    ok = self._region_contains_text(
                        region, text, 2.0, before=before if attempt == 1 else None
                    )
                    if ok:
                        logger.info("QQ 已填入并校验通过（第 %d 次）", attempt)
                        break
                    logger.warning(
                        "QQ 校验失败（第 %d/%d 次）：OCR 未读到目标 QQ",
                        attempt, max_attempts,
                    )
                if verify and not ok:
                    self._save_login_diagnostics(before, region)
                    raise ScriptExecutionError(
                        "QQ 校验失败（已重试 2 次），该账号任务失败，继续下一个账号"
                    )
                if use_paste:
                    clear_clipboard()
            return StepOutcome(step.id, action, "ok", f"输入 {len(text)} 字符")

        if action == "wait_password_filled":
            region_name = str(params.get("region", ""))
            detect = str(params.get("detect", ""))
            region = self._detect_input_box(1) if detect else None
            if detect and region is None:
                raise ScriptExecutionError("自动检测密码框失败，停止等待回填（不盲点固定坐标）")
            if region is None and region_name:
                region = self._region(region_name)
            if region is None:
                raise ScriptExecutionError("wait_password_filled 需要 region 或 detect（方案 B）")
            threshold = float(params.get("ink_threshold", 0.004))
            delay = float(params.get("delay", 0))
            if delay > 0 and not self.dry_run:
                logger.info("等待 %.1f 秒让启动器回填密码", delay)
                self._wait(delay)
            timeout = self._timeout(step, context, 5)
            deadline = time.monotonic() + timeout
            while True:
                frame = self._capture()
                crop = frame[
                    max(0, region.top - self.window_area.top) : max(0, region.top - self.window_area.top + region.height),
                    max(0, region.left - self.window_area.left) : max(0, region.left - self.window_area.left + region.width),
                ]
                ratio = password_ink_ratio(crop)
                # 只记录结论，密码框数值不进日志。
                logger.debug("密码框非空检查：%s", "已有内容" if ratio >= threshold else "仍为空")
                if ratio >= threshold:
                    try:
                        texts = " ".join(
                            block.text for block in self._ocr_engine().read(crop)
                        )
                    except Exception:
                        texts = ""
                    if any(word in texts for word in ("请输入", "密码不能为空", "输入密码")):
                        logger.info("密码框仍是占位文字，等待启动器回填")
                        ratio = 0.0
                if ratio >= threshold:
                    logger.info("密码框已有内容（启动器回填），登录前校验通过")
                    return StepOutcome(step.id, action, "ok", "密码框已有内容")
                if time.monotonic() >= deadline:
                    logger.error("密码没有回填成功（等待 %.0f 秒），该账号失败，继续下一个账号", timeout)
                    raise ScriptExecutionError("密码没有回填成功")
                self._wait(0.4)

        if action in {"wait_image", "click_image"}:
            template = str(params.get("template", ""))
            timeout = self._timeout(step, context, 10)
            threshold = float(params.get("threshold", 0.8))
            optional = bool(params.get("optional", False))
            match = self._match(template, timeout, threshold, optional)
            if match is None:
                return StepOutcome(step.id, action, "skipped", template)
            if action == "click_image":
                assert self.window_area is not None
                if not frame_is_fresh(getattr(self, "last_capture_at", 0.0), 0.5):
                    logger.warning("模板识别帧已过期，重新识别后再点击（防旧坐标盲点）")
                    match = self._match(template, 2.0, threshold, optional=False)
                x = self.window_area.left + match.center[0] + int(clamp(int(params.get("offset_x", 0)), -200, 200))
                y = self.window_area.top + match.center[1] + int(clamp(int(params.get("offset_y", 0)), -200, 200))
                if not self.dry_run:
                    self._activate()
                    cx, cy = clamp_point(
                        x - self.window_area.left, y - self.window_area.top,
                        self.window_area.width, self.window_area.height,
                    )
                    self.controller.click_at(self.window_area.left + cx, self.window_area.top + cy)
            return StepOutcome(step.id, action, "ok", f"{template} score={match.score:.3f}")

        if action in {"wait_text", "ocr_click"}:
            text = str(params.get("text", ""))
            timeout = self._timeout(step, context, 30)
            block = self._wait_text(text, timeout, context, bool(params.get("optional", False)))
            if block is None:
                return StepOutcome(step.id, action, "skipped", text)
            if action == "ocr_click" and block is not None:
                assert self.window_area is not None
                x = self.window_area.left + int(sum(p[0] for p in block.box) / len(block.box))
                y = self.window_area.top + int(sum(p[1] for p in block.box) / len(block.box))
                if not frame_is_fresh(getattr(self, "last_capture_at", 0.0), 0.5):
                    logger.warning("OCR 识别帧已过期，重新识别后再点击（防旧坐标盲点）")
                    block = self._wait_text(text, 2.0, context, optional=False)
                    x = self.window_area.left + int(sum(p[0] for p in block.box) / len(block.box))
                    y = self.window_area.top + int(sum(p[1] for p in block.box) / len(block.box))
                if not self.dry_run:
                    self._activate()
                    cx, cy = clamp_point(
                        x - self.window_area.left, y - self.window_area.top,
                        self.window_area.width, self.window_area.height,
                    )
                    self.controller.click_at(self.window_area.left + cx, self.window_area.top + cy)
            return StepOutcome(step.id, action, "ok", text)

        if action == "press":
            keys = str(params.get("keys", ""))
            if not self.dry_run:
                self._activate()  # 按键必须发给目标窗口，不发给当前前台
            if "," in keys:
                self.controller.hotkey([part.strip() for part in keys.split(",") if part.strip()])
            else:
                self.controller.press(
                    keys,
                    presses=int(clamp(int(params.get("times", 1)), 1, 20)),
                    interval=float(clamp(float(params.get("interval", 0.08)), 0.0, 2.0)),
                )
            return StepOutcome(step.id, action, "ok", keys)

        if action == "screenshot":
            self._capture()  # 诊断图必须新抓，不用任意旧帧
            self._save_debug(str(params.get("name", "step")))
            return StepOutcome(step.id, action, "ok", str(params.get("name", "")))

        raise ScriptExecutionError(f"暂不支持动作: {action}")

    # ---------------------------------------------------------------- public
    def run_script(
        self,
        script_id: str,
        context: RunContext,
        *,
        skip_steps: set[str] | None = None,
    ) -> ScriptRunResult:
        script = self.bundle.scripts.get(script_id)
        if script is None:
            return ScriptRunResult(False, script_id, errors=[f"脚本不存在: {script_id}"])
        outcomes: list[StepOutcome] = []
        errors: list[str] = []
        skip_steps = skip_steps or set()
        script_started = time.monotonic()
        logger.info("===== 脚本开始：%s（%s）=====", script_id, script.name)
        for step in script.steps:
            self.control.checkpoint()
            if step.id in skip_steps:
                logger.info("步骤跳过：%s（%s），原因：命令行跳过", step.id, step.action)
                outcomes.append(StepOutcome(step.id, step.action, "skipped", "命令行跳过"))
                continue
            if not self._condition(step.when, context):
                logger.info(
                    "步骤跳过：%s（%s），原因：条件不满足 %s", step.id, step.action, step.when
                )
                outcomes.append(StepOutcome(step.id, step.action, "skipped", step.when))
                continue
            step_started = time.monotonic()
            try:
                outcome = self._run_step(step, context)
                outcomes.append(outcome)
                logger.info(
                    "步骤完成：%s（%s）状态=%s 耗时=%.1fs %s",
                    step.id, step.action, outcome.status,
                    time.monotonic() - step_started, outcome.detail,
                )
            except RunStopped:
                # 用户点了“结束运行”：不要伪装成步骤失败，交给 runner 正常收尾。
                raise
            except Exception as exc:
                logger.error(
                    "步骤失败：%s（%s）耗时=%.1fs 原因：%s",
                    step.id, step.action, time.monotonic() - step_started, exc,
                )
                screenshot = self._save_debug(step.id or "error")
                outcomes.append(StepOutcome(step.id, step.action, "failed", str(exc), screenshot))
                errors.append(f"{step.id or step.action}: {exc}")
                break
        logger.info(
            "===== 脚本结束：%s %s，总耗时 %.1fs =====",
            script_id, "成功" if not errors else "失败",
            time.monotonic() - script_started,
        )
        return ScriptRunResult(not errors, script_id, outcomes, errors)
