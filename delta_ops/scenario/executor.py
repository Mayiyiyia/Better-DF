"""P3 线性脚本执行器（只实现登录所需动作）。

只做常规截图/OCR/键鼠输入；不读取内存、不注入、不保存密码。
"""

from __future__ import annotations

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
from ..controller import Controller
from ..diagnostics.ocr import create_ocr_engine
from ..vision import Region, ScreenCapture, TemplateMatcher, VisionError, save_frame
from ..windows import (
    client_area,
    find_window,
    focus_window,
    is_foreground,
    list_windows,
)
from .loader import load_yaml_file
from .models import AtomicScript, RunContext, ScenarioBundle, ScriptStep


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
    ) -> None:
        self.bundle = bundle
        self.templates_dir = Path(templates_dir)
        self.matcher = TemplateMatcher(self.templates_dir)
        self.profiles = load_yaml_file(Path(profile_path)) or {}
        self.capture = ScreenCapture()
        self.controller = Controller(dry_run=dry_run, jitter_px=0 if dry_run else 1)
        self.dry_run = dry_run
        self.window_hwnd = 0
        self.window_area: Region | None = None
        self.window_class = str(self.profiles.get("window", {}).get("class_name", ""))
        self.window_title = str(self.profiles.get("window", {}).get("title", "三角洲行动"))
        self.last_frame: np.ndarray | None = None
        self._ocr = None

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
                    return item, self.window_area
            if time.monotonic() >= deadline:
                raise ScriptExecutionError(f"未找到窗口: title={title or self.window_title!r} class={class_name!r}")
            time.sleep(0.4)

    def _activate(self, title: str = "", class_name: str = "") -> None:
        item, _area = self._window(title, class_name)
        if self.dry_run:
            return
        if not is_foreground(item.hwnd):
            focus_window(item.hwnd, settle=0.3)
        if not is_foreground(item.hwnd):
            raise ScriptExecutionError("目标窗口未在前台；为避免误点，已停止")
        time.sleep(0.15)

    def _capture(self) -> np.ndarray:
        if self.window_area is None:
            self._window()
        assert self.window_area is not None
        result = self.capture.capture(self.window_area)
        self.last_frame = result.frame
        return result.frame

    # ---------------------------------------------------------------- helpers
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
            return max(0.1, float(value))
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
            save_frame(self.last_frame, path)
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
            frame = self._capture()
            blocks = engine.read(frame)
            for block in blocks:
                if text in block.text:
                    return block
            if time.monotonic() >= deadline:
                if optional:
                    return None
                raise ScriptExecutionError(f"等待文字超时: {text}")
            time.sleep(0.5)

    def _match(self, template: str, timeout: float, threshold: float, optional: bool = False):
        if self.dry_run:
            return None
        deadline = time.monotonic() + timeout
        while True:
            frame = self._capture()
            match = self.matcher.match(frame, template, threshold=threshold, scales=(1.0, 1.01, 0.99))
            if match is not None:
                return match
            if time.monotonic() >= deadline:
                if optional:
                    return None
                raise ScriptExecutionError(f"等待模板超时: {template}")
            time.sleep(0.35)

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
                time.sleep(max(0.0, seconds))
            return StepOutcome(step.id, action, "ok", f"{seconds}s")

        if action == "launch":
            path = str(params.get("path", ""))
            if not path or not Path(path).exists():
                raise ScriptExecutionError(f"启动路径不存在: {path}")
            if not self.dry_run:
                os.startfile(path)
            wait_window = str(params.get("wait_window", ""))
            if wait_window:
                self._window(wait_window, "", self._timeout(step, context, 60))
            return StepOutcome(step.id, action, "ok", path)

        if action == "close_process":
            name = str(params.get("name", ""))
            if not name:
                raise ScriptExecutionError("close_process 缺少 name")
            if not self.dry_run:
                completed = subprocess.run(
                    ["taskkill", "/F", "/IM", name],
                    capture_output=True,
                    text=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                if completed.returncode not in (0, 128):
                    raise ScriptExecutionError(
                        f"关闭进程失败: {name}: {completed.stderr.strip() or completed.stdout.strip()}"
                    )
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
                self.controller.click_at(x, y)
            return StepOutcome(step.id, action, "ok", f"{x},{y}")

        if action == "type_text":
            text = str(params.get("text", ""))
            region_name = str(params.get("region", ""))
            if region_name:
                region = self._region(region_name)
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
                time.sleep(0.15)
                if params.get("clear", True):
                    self.controller.hotkey(["ctrl", "a"])
                    self.controller.press("delete")
                if params.get("paste") and set_clipboard_text(text):
                    self.controller.hotkey(["ctrl", "v"])
                else:
                    self.controller.type_text(text, interval=0.03)
                clear_clipboard()
            return StepOutcome(step.id, action, "ok", f"输入 {len(text)} 字符")

        if action == "wait_password_filled":
            region_name = str(params.get("region", ""))
            if not region_name:
                raise ScriptExecutionError("wait_password_filled 需要 region（方案 B）")
            region = self._region(region_name)
            threshold = float(params.get("ink_threshold", 0.004))
            timeout = self._timeout(step, context, 10)
            deadline = time.monotonic() + timeout
            while True:
                frame = self._capture()
                crop = frame[
                    max(0, region.top - self.window_area.top) : max(0, region.top - self.window_area.top + region.height),
                    max(0, region.left - self.window_area.left) : max(0, region.left - self.window_area.left + region.width),
                ]
                ratio = password_ink_ratio(crop)
                if ratio >= threshold:
                    return StepOutcome(step.id, action, "ok", f"ink={ratio:.4f}")
                if time.monotonic() >= deadline:
                    raise ScriptExecutionError("密码框未回填；请检查启动器是否保存了该 QQ 的密码")
                time.sleep(0.4)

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
                x = self.window_area.left + match.center[0] + int(params.get("offset_x", 0))
                y = self.window_area.top + match.center[1] + int(params.get("offset_y", 0))
                if not self.dry_run:
                    self._activate()
                    self.controller.click_at(x, y)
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
                if not self.dry_run:
                    self._activate()
                    self.controller.click_at(x, y)
            return StepOutcome(step.id, action, "ok", text)

        if action == "press":
            keys = str(params.get("keys", ""))
            if "," in keys:
                self.controller.hotkey([part.strip() for part in keys.split(",") if part.strip()])
            else:
                self.controller.press(keys, presses=int(params.get("times", 1)), interval=float(params.get("interval", 0.08)))
            return StepOutcome(step.id, action, "ok", keys)

        if action == "screenshot":
            if self.last_frame is None:
                self._capture()
            self._save_debug(str(params.get("name", "step")))
            return StepOutcome(step.id, action, "ok", str(params.get("name", "")))

        raise ScriptExecutionError(f"P3 暂不支持动作: {action}")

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
        for step in script.steps:
            if step.id in skip_steps:
                outcomes.append(StepOutcome(step.id, step.action, "skipped", "命令行跳过"))
                continue
            if not self._condition(step.when, context):
                outcomes.append(StepOutcome(step.id, step.action, "skipped", step.when))
                continue
            try:
                outcome = self._run_step(step, context)
                outcomes.append(outcome)
            except Exception as exc:
                screenshot = self._save_debug(step.id or "error")
                outcomes.append(StepOutcome(step.id, step.action, "failed", str(exc), screenshot))
                errors.append(f"{step.id or step.action}: {exc}")
                break
        return ScriptRunResult(not errors, script_id, outcomes, errors)
