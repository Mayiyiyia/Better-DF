"""启动器/游戏状态机：识别当前页面，再决定点击和等待。

登录闭环（1.1.0）：点登录前必须校验 QQ 已正确填入且密码框非空
（方案 B，只判有无不读密码）；确认后只点一次，等待状态转移到
登录提示/首页/游戏，超时停下来报告并截图，绝不连点。
“登录中”视为已点击后的等待状态，不可点击。失败重试交外层
（AutoMAS 整轮重跑），本状态机不原地重试登录。
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Callable

from .constants import CAPTURE_DIR, OCR_INTERVAL, POLL_NORMAL, SCAN_INTERVAL, TEMPLATE_DIR
from .logging_setup import mask_qq
from .login_vision import detect_input_boxes, login_error_reason, mask_login_credentials
from .controller import Controller
from .crafting.window import find_game_window
from .diagnostics.ocr import create_ocr_engine
from .run_control import RunControl
from .vision import Region, ScreenCapture, TemplateMatcher, VisionError, save_frame
from .windows import (
    WindowInfo,
    client_area,
    find_window,
    focus_window,
    foreground_hwnd,
    is_foreground,
    list_windows,
)

logger = logging.getLogger(__name__)

CONSENT_TEMPLATE = "login_consent_button.png"
START_TEMPLATE = "login_start_game_button.png"
LOGIN_TEMPLATE = "login_button.png"
CONSENT_TEXTS = {"阅读并同意", "同意", "同意并继续"}
CONSENT_MARKERS = ("登录提示", "尊敬的用户", "阅读并勾选同意")
START_TEXTS = {"开始游戏", "进入游戏"}
UPDATE_TEXTS = {"更新游戏", "立即更新", "下载更新"}
UPDATE_MARKERS = ("更新游戏", "立即更新", "下载更新", "正在更新", "更新中")
OBSERVATION_MARKER = "观察期"
OBSERVATION_OK_TEXTS = ("确定", "确认", "我知道了", "知道了")


class StateMachineError(RuntimeError):
    pass


class CaptchaRequired(StateMachineError):
    """启动器出现验证码：关掉启动器，该账号失败，继续下一个账号。"""


class GameUpdateRequired(StateMachineError):
    """游戏需要更新：日志报告并结束整轮任务，不点更新按钮。"""


class LoginCredentialsError(StateMachineError):
    """登录前校验未通过（QQ 未填对/密码框为空），未点击登录即停止。"""


class LoginTransitionTimeout(StateMachineError):
    """点击登录一次后状态未转移，停止报告，不重复点击。"""


class LoginRejectedError(StateMachineError):
    """启动器明确提示登录失败/异常错误码，立即停止报告，不连点、不等超时。"""


class LauncherState:
    GAME = "game"
    CONSENT = "consent"
    OBSERVATION = "observation"
    HOME = "home"
    LOGIN = "login"
    LOGIN_ERROR = "login_error"
    UNKNOWN = "unknown"


@dataclass
class StateSnapshot:
    state: str
    detail: str = ""
    window: WindowInfo | None = None


class LauncherStateMachine:
    """只负责启动器登录后的确认、开始游戏、等待游戏窗口。"""

    def __init__(
        self,
        *,
        matcher: TemplateMatcher | None = None,
        capture: ScreenCapture | None = None,
        controller: Controller | None = None,
        ocr=None,
        control: RunControl | None = None,
        verify_credentials: Callable | None = None,
        login_transition_timeout: float = 45.0,
        consent_transition_timeout: float = 15.0,
    ) -> None:
        self.matcher = matcher or TemplateMatcher(TEMPLATE_DIR)
        self.capture = capture or ScreenCapture()
        self.controller = controller or Controller(dry_run=False)
        self._ocr = ocr
        self.control = control or RunControl()
        self.last_snapshot: StateSnapshot | None = None
        # 同一轮里的 detect / 点击辅助复用同一帧和 OCR 结果；点击后立即失效。
        self._cached_frame = None
        self._cached_region = None
        self._cached_frame_at = 0.0
        self._cached_hwnd = 0
        self._cached_blocks_frame = None
        self._cached_blocks: list = []
        self._last_ocr_at = 0.0
        self._last_login_ocr_at = 0.0
        # 可注入的登录前校验（测试用假校验）；默认走真实输入框检测。
        self._verify_credentials_hook = verify_credentials
        self.login_transition_timeout = float(login_transition_timeout)
        self.consent_transition_timeout = float(consent_transition_timeout)
        self._match_log_state: dict[str, bool] = {}

    def _wait(self, seconds: float) -> None:
        self.control.wait(seconds)

    def _ocr_engine(self):
        if self._ocr is None:
            self._ocr = create_ocr_engine(True)
        return self._ocr


    @staticmethod
    def _consent_block(blocks):
        for block in blocks:
            value = plain(block.text)
            if "我已" in value or "拒绝" in value:
                continue
            if value in {"同意", "同意并继续"}:
                return block
            if "阅读并同意" in value and len(value) <= 8:
                return block
        return None

    @staticmethod
    def _consent_marker(blocks) -> bool:
        for block in blocks:
            value = plain(block.text)
            if any(marker in value for marker in CONSENT_MARKERS):
                return True
        return False

    @staticmethod
    def _observation_ok_block(blocks):
        """观察期弹窗：必须同时看到“观察期”和“确定”，避免误点普通弹窗。"""
        from .ocr_rules import find_text

        if not any(OBSERVATION_MARKER in plain(getattr(block, "text", "")) for block in blocks):
            return None
        return find_text(blocks, OBSERVATION_OK_TEXTS, min_score=0.68)

    def _launcher_window(self) -> WindowInfo | None:
        return find_window("三角洲行动")

    def _captcha_visible(self, launcher_hwnd: int) -> bool:
        """检测登录验证码窗口（标题或前台窗口 OCR）。"""
        for window in list_windows():
            title = window.title
            if "三角洲" in title or "Delta" in title:
                continue
            if any(word in title for word in ("验证码", "安全验证", "身份验证")):
                logger.warning("检测到验证码窗口：%s", title)
                return True
        fg_hwnd = foreground_hwnd()
        if not fg_hwnd or fg_hwnd == launcher_hwnd:
            return False
        area = client_area(fg_hwnd)
        if area is None or area.width < 120 or area.height < 80:
            return False
        try:
            frame = self.capture.capture(Region(area.x, area.y, area.width, area.height)).frame
            # 验证码检查读的是另一个前台窗口，不要覆盖主窗口的帧/OCR 缓存。
            texts = " ".join(block.text for block in self._ocr_engine().read(frame))
        except Exception:
            return False
        if any(
            word in texts
            for word in ("验证码", "安全验证", "选择最符合描述", "请完成验证", "拖动滑块")
        ):
            logger.warning("前台窗口 OCR 命中验证码：%s", texts[:80])
            return True
        return False

    def _frame(self, window: WindowInfo):
        now = time.monotonic()
        if (
            self._cached_frame is not None
            and self._cached_hwnd == window.hwnd
            and self._cached_region is not None
            and now - self._cached_frame_at < 0.15
        ):
            return self._cached_frame, self._cached_region
        area = client_area(window.hwnd)
        if area is None:
            return None, None
        self.capture.window_hwnd = window.hwnd
        region = Region(area.x, area.y, area.width, area.height)
        frame = self.capture.capture(region).frame
        self._cached_frame = frame
        self._cached_region = region
        self._cached_frame_at = now
        self._cached_hwnd = window.hwnd
        self._cached_blocks_frame = None
        self._cached_blocks = []
        return frame, region

    def _invalidate_frame(self) -> None:
        """点击/按键后画面会变，下一轮必须重新截图和 OCR。"""
        self._cached_frame = None
        self._cached_region = None
        self._cached_frame_at = 0.0
        self._cached_blocks_frame = None
        self._cached_blocks = []

    def _match(self, frame, template: str, threshold: float = 0.80):
        if frame is None:
            return None
        started = time.monotonic()
        try:
            match = self.matcher.match(frame, template, threshold=threshold, scales=(1.0, 1.01, 0.99))
        except VisionError:
            match = None
        hit = match is not None
        # 模板判定细节进 DEBUG；只在命中状态变化时写，避免轮询刷屏。
        if self._match_log_state.get(template) != hit:
            self._match_log_state[template] = hit
            elapsed_ms = int((time.monotonic() - started) * 1000)
            if hit:
                logger.debug(
                    "模板判定：%s 命中 得分=%.3f 阈值=%.2f 耗时=%dms",
                    template, match.score, threshold, elapsed_ms,
                )
            else:
                logger.debug(
                    "模板判定：%s 未命中 阈值=%.2f 耗时=%dms",
                    template, threshold, elapsed_ms,
                )
        return match

    def _blocks(self, frame) -> list:
        if frame is None:
            return []
        if frame is self._cached_blocks_frame:
            return self._cached_blocks
        try:
            engine = self._ocr_engine()
            if not engine.available:
                return []
            blocks = list(engine.read(frame))
        except Exception:
            return []
        self._cached_blocks_frame = frame
        self._cached_blocks = blocks
        return blocks

    def _texts(self, frame) -> list[str]:
        return [block.text for block in self._blocks(frame)]

    def detect(self) -> StateSnapshot:
        game = find_game_window()
        if game is not None:
            snapshot = StateSnapshot(LauncherState.GAME, game.title, game)
            self.last_snapshot = snapshot
            return snapshot
        window = self._launcher_window()
        if window is None:
            snapshot = StateSnapshot(LauncherState.UNKNOWN, "未找到启动器窗口")
            self.last_snapshot = snapshot
            return snapshot
        # 不在这里抢前台：登录时可能弹出独立验证码窗口，抢焦点会让用户无法操作。
        frame, _region = self._frame(window)
        if self._match(frame, CONSENT_TEMPLATE, 0.78):
            snapshot = StateSnapshot(LauncherState.CONSENT, "登录提示", window)
        elif self._match(frame, START_TEMPLATE, 0.78):
            # 首页上可能盖着账号观察期弹窗；观察期确认最多每 0.8 秒做一次 OCR。
            now = time.monotonic()
            if now - self._last_ocr_at >= OCR_INTERVAL:
                self._last_ocr_at = now
                if self._observation_ok_block(self._blocks(frame)) is not None:
                    snapshot = StateSnapshot(LauncherState.OBSERVATION, "账号观察期弹窗（OCR）", window)
                else:
                    snapshot = StateSnapshot(LauncherState.HOME, "启动器首页", window)
            else:
                snapshot = StateSnapshot(LauncherState.HOME, "启动器首页（模板）", window)
        elif self._match(frame, LOGIN_TEMPLATE, 0.78):
            snapshot = StateSnapshot(LauncherState.LOGIN, "启动器登录页（模板）", window)
        else:
            now = time.monotonic()
            if now - self._last_ocr_at < OCR_INTERVAL:
                snapshot = StateSnapshot(LauncherState.UNKNOWN, "OCR 节流等待", window)
                self.last_snapshot = snapshot
                return snapshot
            self._last_ocr_at = now
            blocks = self._blocks(frame)
            plain_texts = {plain(block.text) for block in blocks}
            error_reason = login_error_reason([block.text for block in blocks])
            consent_block = self._consent_block(blocks)
            if error_reason:
                snapshot = StateSnapshot(LauncherState.LOGIN_ERROR, error_reason, window)
                self.last_snapshot = snapshot
                return snapshot
            if self._observation_ok_block(blocks) is not None:
                snapshot = StateSnapshot(LauncherState.OBSERVATION, "账号观察期弹窗（OCR）", window)
            elif consent_block is not None or plain_texts & CONSENT_TEXTS or self._consent_marker(blocks):
                snapshot = StateSnapshot(LauncherState.CONSENT, "登录提示（OCR）", window)
            elif plain_texts & START_TEXTS or any("开始游戏" in text for text in plain_texts):
                snapshot = StateSnapshot(LauncherState.HOME, "首页（OCR）", window)
            elif plain_texts & UPDATE_TEXTS or any(
                marker in text for text in plain_texts for marker in UPDATE_MARKERS
            ):
                snapshot = StateSnapshot(LauncherState.HOME, "首页-更新按钮（OCR）", window)
            elif any("密码登录" in text or "快速安全登录" in text for text in plain_texts):
                snapshot = StateSnapshot(LauncherState.LOGIN, "启动器登录页", window)
            else:
                snapshot = StateSnapshot(LauncherState.UNKNOWN, "未识别页面", window)
        self.last_snapshot = snapshot
        return snapshot

    # ---------------------------------------------------------- 登录前校验
    @staticmethod
    def _input_boxes(frame) -> list[tuple[int, int, int, int]]:
        """启动器右侧浅色输入框（上=QQ，下=密码），返回帧内坐标。

        与 executor 共用 login_vision.detect_input_boxes（多阈值
        170→160→150 回退，防动态亮背景冲掉检测）。
        """
        return detect_input_boxes(frame)

    def _verify_login_credentials(self, window: WindowInfo, qq: str) -> tuple[bool, str]:
        """校验 QQ 已填对且密码框非空；只判有无，不读/不记密码内容。"""
        if self._verify_credentials_hook is not None:
            return self._verify_credentials_hook(window, qq)
        # 输入框检测轮询重试 4 秒：动态背景/页面未稳时一帧 0 候选
        # 不直接判死（2026-12-20 实测亮背景单帧检测失败）。
        frame = None
        boxes: list[tuple[int, int, int, int]] = []
        deadline = time.monotonic() + 4.0
        while True:
            self._invalidate_frame()
            frame, _region = self._frame(window)
            if frame is not None:
                boxes = self._input_boxes(frame)
                if len(boxes) >= 2:
                    break
            if time.monotonic() >= deadline:
                break
            self._wait(0.3)
        if frame is None:
            return False, "无法截图校验登录输入框"
        if len(boxes) < 2:
            return False, f"未检测到账号/密码输入框（4 秒轮询后找到 {len(boxes)} 个）"
        qq_box, password_box = boxes[0], boxes[1]
        wanted = "".join(ch for ch in str(qq) if ch.isdigit())
        if not wanted:
            return False, "目标 QQ 无效"
        # OCR 前移开鼠标，避免指针遮挡 QQ 数字（框坐标为帧内坐标）。
        try:
            _frame, _region = self._frame(window)
            if _region is not None:
                mx = max(_region.left + 12, _region.left + qq_box[0] - 60)
                my = _region.top + qq_box[1] + qq_box[3] // 2
                self.controller.move_to(mx, my)
                logger.info("登录前校验：已将鼠标移开输入框，避免遮挡 QQ 数字")
                self._invalidate_frame()
                frame, _region = self._frame(window)
                if frame is not None:
                    boxes = self._input_boxes(frame)
                    if len(boxes) >= 2:
                        qq_box, password_box = boxes[0], boxes[1]
        except Exception as exc:
            logger.warning("移开鼠标失败，继续校验：%s", exc)
        try:
            engine = self._ocr_engine()
            if not engine.available:
                return False, "OCR 不可用，无法校验 QQ 输入"
            x, y, w, h = qq_box
            recognized = "".join(
                ch
                for block in engine.read(frame[y:y + h, x:x + w])
                for ch in str(block.text)
                if ch.isdigit()
            )
        except Exception as exc:
            return False, f"QQ 输入框 OCR 校验异常：{exc}"
        if wanted not in recognized:
            logger.debug("登录前校验：QQ 输入框内容与目标账号不一致（内容已打码）")
            return False, "QQ 输入框未填入目标账号"
        # 密码框只判非空：深色像素占比 + 占位文字排除，数值不进日志。
        try:
            import cv2

            x, y, w, h = password_box
            crop = frame[y:y + h, x:x + w]
            gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
            filled = float((gray < 110).mean()) >= 0.015
            if filled:
                texts = " ".join(
                    block.text for block in self._ocr_engine().read(crop)
                )
                if any(word in texts for word in ("请输入", "密码不能为空", "输入密码")):
                    filled = False
        except Exception as exc:
            return False, f"密码框非空校验异常：{exc}"
        if not filled:
            return False, "密码没有回填成功"
        return True, "QQ 已填入且密码框已有内容（启动器回填）"

    def _login_error_reason(self, window: WindowInfo) -> str | None:
        """OCR 检查登录失败/异常错误码横幅；无横幅返回 None。"""
        frame, _region = self._frame(window)
        if frame is None:
            return None
        return login_error_reason([block.text for block in self._blocks(frame)])

    def _login_button_state(self, window: WindowInfo) -> str:
        """登录按钮状态：ready=可点 / busy=登录中不可点 / unknown。"""
        frame, _region = self._frame(window)
        if frame is None:
            return "unknown"
        texts = {plain(block.text) for block in self._blocks(frame)}
        if "登录" in texts:
            return "ready"
        if "登录中" in texts:
            return "busy"
        return "unknown"

    def _save_failure_screenshot(self, tag: str, window: WindowInfo | None = None) -> str:
        """失败截图；无条件遮挡 QQ/密码相对区域后再保存。"""
        try:
            target = window or self._launcher_window()
            if target is None:
                return ""
            frame, _region = self._frame(target)
            if frame is None:
                return ""
            # 无条件遮挡：检测 0 候选时 QQ 明文也绝不进截图。
            frame = mask_login_credentials(frame, self._input_boxes(frame))
            CAPTURE_DIR.mkdir(parents=True, exist_ok=True)
            path = CAPTURE_DIR / f"{tag}_{int(time.time())}.png"
            save_frame(frame, path)
            logger.error("失败截图已保存（QQ/密码区域已遮挡）：%s", path)
            return str(path)
        except Exception as exc:
            logger.warning("保存失败截图失败：%s", exc)
            return ""

    def _activate(self, window: WindowInfo) -> None:
        if not is_foreground(window.hwnd):
            focus_window(window.hwnd, settle=0.25)

    def _click_template(self, window: WindowInfo, template: str) -> bool:
        frame, region = self._frame(window)
        match = self._match(frame, template, 0.78)
        if match is None or region is None:
            return False
        self._activate(window)
        x = region.left + int(match.center[0])
        y = region.top + int(match.center[1])
        self.controller.click_at(x, y)
        logger.info("状态机：点击模板 %s，坐标 (%d,%d)", template, x, y)
        logger.debug("模板点击细节：%s 得分=%.3f", template, match.score)
        self._invalidate_frame()
        return True

    def _click_text(self, window: WindowInfo, texts: set[str]) -> bool:
        """模板缺失时的 OCR 兜底；只匹配完整短文本，避免点到“我已详细阅读并同意”复选框。"""
        frame, region = self._frame(window)
        if frame is None or region is None:
            return False
        try:
            engine = self._ocr_engine()
            if not engine.available:
                return False
            for block in self._blocks(frame):
                if plain(block.text) in texts:
                    self._activate(window)
                    x = region.left + int(sum(p[0] for p in block.box) / len(block.box))
                    y = region.top + int(sum(p[1] for p in block.box) / len(block.box))
                    self.controller.click_at(x, y)
                    logger.info("状态机：OCR 点击「%s」(%d,%d)", block.text, x, y)
                    self._invalidate_frame()
                    return True
        except Exception:
            return False
        return False

    def _update_visible(self, window: WindowInfo) -> str:
        """只检测更新按钮/更新中文字，不点击；命中返回文字。"""
        from .ocr_rules import find_text

        frame, region = self._frame(window)
        if frame is None or region is None:
            return ""
        blocks = self._blocks(frame)
        for block in blocks:
            if plain(block.text) in UPDATE_TEXTS or any(
                marker in block.text for marker in ("正在更新", "更新中")
            ):
                return block.text
        match = find_text(blocks, ("更新游戏", "立即更新", "下载更新"), min_score=0.70)
        return match.text if match is not None else ""

    def _click_consent(self, window: WindowInfo) -> bool:
        """点击“阅读并同意”；OCR 找不到按钮时按弹窗按钮位置兜底。"""
        frame, region = self._frame(window)
        if frame is None or region is None:
            return False
        blocks = self._blocks(frame)
        block = self._consent_block(blocks)
        if block is None and not self._consent_marker(blocks):
            return False
        self._activate(window)
        if block is None:
            logger.warning("状态机：OCR 未定位“阅读并同意”按钮，等待下一次识别")
            return False
        x = region.left + int(sum(p[0] for p in block.box) / len(block.box))
        y = region.top + int(sum(p[1] for p in block.box) / len(block.box))
        self.controller.click_at(x, y)
        logger.info("状态机：点击「%s」同意 (%d,%d)", block.text, x, y)
        self._invalidate_frame()
        return True

    def _click_observation_ok(self, window: WindowInfo) -> bool:
        """观察期弹窗：OCR 同时找到“观察期”和“确定”后点确定。"""
        frame, region = self._frame(window)
        if frame is None or region is None:
            return False
        match = self._observation_ok_block(self._blocks(frame))
        if match is None:
            logger.warning("状态机：观察期弹窗未定位到“确定”按钮，等待下一次识别")
            return False
        self._activate(window)
        x = region.left + match.center[0]
        y = region.top + match.center[1]
        self.controller.click_at(x, y)
        logger.info("状态机：点击观察期弹窗「%s」(%d,%d)", match.text, x, y)
        self._invalidate_frame()
        return True

    def _click_login(self, window: WindowInfo) -> bool:
        """登录页：模板优先，缺失/未命中再 OCR 找“登录”按钮。"""
        if self._click_template(window, LOGIN_TEMPLATE):
            return True
        now = time.monotonic()
        if now - self._last_login_ocr_at < OCR_INTERVAL:
            return False
        self._last_login_ocr_at = now
        frame, region = self._frame(window)
        if frame is None or region is None:
            return False
        try:
            engine = self._ocr_engine()
            if not engine.available:
                return False
            for block in self._blocks(frame):
                if plain(block.text) == "登录":  # “登录中”不可点击
                    self._activate(window)
                    x = region.left + int(sum(p[0] for p in block.box) / len(block.box))
                    y = region.top + int(sum(p[1] for p in block.box) / len(block.box))
                    self.controller.click_at(x, y)
                    logger.info("状态机：登录页点击登录 (%d,%d)", x, y)
                    self._invalidate_frame()
                    return True
        except Exception:
            return False
        return False

    def run_until_game(
        self,
        timeout: float = 180.0,
        *,
        qq: str = "",
        credentials_verified: bool = False,
        fill_credentials: Callable[[], bool] | None = None,
    ) -> WindowInfo:
        """等待进入游戏；登录只点一次且点前必校验。

        qq: 目标账号 QQ（只用于校验输入框，日志打码）。
        credentials_verified: 调用方已通过脚本填入并校验；状态机点前仍复核。
        fill_credentials: 回到登录页时补填 QQ 的回调（consent 路径），最多调用一次。
        """
        started = time.monotonic()
        deadline = started + timeout
        start_clicks = 0
        observation_clicks = 0
        MAX_START_CLICKS = 3
        MAX_OBSERVATION_CLICKS = 2
        last_start_click = 0.0
        last_state = ""
        state_since = started
        login_since = 0.0
        login_hinted = False
        last_captcha_check = 0.0
        last_error_check = 0.0
        last_text_check = 0.0
        login_clicked = False
        login_click_at = 0.0
        fill_attempted = False
        consent_click_at = 0.0
        logger.info(
            "===== 启动器状态机：等待进入游戏（总超时 %.0fs，目标账号 %s）=====",
            timeout, mask_qq(qq) if qq else "未指定",
        )
        while time.monotonic() < deadline:
            self.control.checkpoint()
            snapshot = self.detect()
            if snapshot.detail == "OCR 节流等待":
                self._wait(POLL_NORMAL)
                continue
            now = time.monotonic()
            if snapshot.state != last_state:
                logger.info(
                    "状态机：%s（%s），已用时 %.1fs",
                    snapshot.state, snapshot.detail, now - started,
                )
                if login_clicked and snapshot.state in (
                    LauncherState.CONSENT, LauncherState.HOME,
                    LauncherState.GAME, LauncherState.OBSERVATION,
                ):
                    logger.info(
                        "登录验证：点击后 %.1fs 状态转移到 %s",
                        now - login_click_at, snapshot.state,
                    )
                last_state = snapshot.state
                state_since = now
                login_since = now if snapshot.state == LauncherState.LOGIN else 0.0
                login_hinted = False
                if snapshot.state in (
                    LauncherState.LOGIN, LauncherState.HOME, LauncherState.GAME,
                ):
                    consent_click_at = 0.0  # UNKNOWN 抖动不清零，防绕过只点一次
            if (
                snapshot.state == LauncherState.LOGIN
                and login_since
                and not login_hinted
                and now - login_since > 25.0
            ):
                login_hinted = True
                logger.warning(
                    "登录页停留超过 25 秒：如出现验证码将关闭启动器并跳过该账号。"
                )
            if (
                snapshot.state == LauncherState.LOGIN
                and snapshot.window is not None
                and login_since
                and now - login_since > 5.0
                and now - last_captcha_check > 3.0
            ):
                last_captcha_check = now
                if self._captcha_visible(snapshot.window.hwnd):
                    self._save_failure_screenshot("login_captcha", snapshot.window)
                    raise CaptchaRequired("检测到启动器验证码，关闭启动器，该账号失败，继续下一个账号")
            if snapshot.state == LauncherState.LOGIN_ERROR:
                self._save_failure_screenshot("login_error_banner", snapshot.window)
                raise LoginRejectedError(
                    f"{snapshot.detail}；已立即停止，不再点击登录、"
                    "不等超时。请手动在启动器处理该账号"
                    "（确认密码保存/账号状态）后整轮重跑"
                )
            if snapshot.state == LauncherState.GAME:
                assert snapshot.window is not None
                logger.info("===== 已进入游戏，总用时 %.1fs =====", now - started)
                return snapshot.window
            if snapshot.state == LauncherState.OBSERVATION:
                assert snapshot.window is not None
                if observation_clicks >= MAX_OBSERVATION_CLICKS:
                    self._save_failure_screenshot("observation_stuck", snapshot.window)
                    raise StateMachineError(
                        "观察期弹窗已点击 2 次仍未消失，已停止重复点击；请手动处理后重跑"
                    )
                if self._click_observation_ok(snapshot.window):
                    observation_clicks += 1
                    self._wait(SCAN_INTERVAL)
                    continue
            if snapshot.state == LauncherState.CONSENT:
                assert snapshot.window is not None
                if consent_click_at:
                    if now - consent_click_at > self.consent_transition_timeout:
                        self._save_failure_screenshot("consent_timeout", snapshot.window)
                        raise StateMachineError(
                            "点击“阅读并同意”后状态未转移，已停止，不再重复点击；"
                            "请查看失败截图与日志"
                        )
                    self._wait(POLL_NORMAL)
                    continue
                if self._click_template(snapshot.window, CONSENT_TEMPLATE) or self._click_consent(
                    snapshot.window
                ):
                    consent_click_at = time.monotonic()
                    logger.info("状态机：已点击“阅读并同意”（本次只点一次），等待状态转移")
                    self._wait(SCAN_INTERVAL)
                    continue
                if now - state_since > 30.0:
                    self._save_failure_screenshot("consent_button_missing", snapshot.window)
                    raise StateMachineError("登录提示页未定位到“阅读并同意”按钮，已停止")
            if snapshot.state == LauncherState.HOME:
                assert snapshot.window is not None
                text_check_due = now - last_text_check >= OCR_INTERVAL
                if text_check_due:
                    last_text_check = now
                if text_check_due:
                    update_text = self._update_visible(snapshot.window)
                    if update_text:
                        logger.error(
                            "游戏需要更新（检测到「%s」），结束任务，请手动更新后再运行",
                            update_text,
                        )
                        raise GameUpdateRequired(
                            f"游戏需要更新（{update_text}），任务结束"
                        )
                if start_clicks >= MAX_START_CLICKS:
                    if now - last_start_click > 60.0:
                        self._save_failure_screenshot("start_game_stuck", snapshot.window)
                        raise StateMachineError(
                            "“开始游戏”已点击 3 次且 60 秒未出现游戏窗口，"
                            "已停止重复点击；请查看失败截图与日志"
                        )
                elif now - last_start_click > 8.0:
                    started_game = self._click_template(snapshot.window, START_TEMPLATE)
                    if not started_game and text_check_due:
                        started_game = self._click_text(snapshot.window, START_TEXTS)
                    if started_game:
                        start_clicks += 1
                        last_start_click = now
                        logger.info("状态机：已点击开始游戏（第 %d 次），等待游戏窗口", start_clicks)
                        self._wait(SCAN_INTERVAL)
                        continue
            if snapshot.state == LauncherState.LOGIN:
                assert snapshot.window is not None
                # 错误横幅优先：点前/点后出现都立即失败，不连点、不等 45 秒。
                if now - last_error_check >= OCR_INTERVAL:
                    last_error_check = now
                    error_reason = self._login_error_reason(snapshot.window)
                    if error_reason:
                        self._save_failure_screenshot(
                            "login_error_banner", snapshot.window
                        )
                        raise LoginRejectedError(
                            f"{error_reason}；已立即停止，不再点击登录、"
                            "不等超时。请手动在启动器处理该账号"
                            "（确认密码保存/账号状态）后整轮重跑"
                        )
                if login_clicked:
                    # 已点过一次：只等待转移，绝不连点（“登录中”同理）。
                    if now - login_click_at > self.login_transition_timeout:
                        self._save_failure_screenshot("login_transition_timeout", snapshot.window)
                        raise LoginTransitionTimeout(
                            f"点击登录后 {self.login_transition_timeout:.0f} 秒未出现"
                            "登录提示/启动器首页/游戏，已停止且不再重复点击；"
                            "请查看失败截图与日志，确认账号密码回填与验证码状态"
                        )
                    self._wait(POLL_NORMAL)
                    continue
                if not qq:
                    self._save_failure_screenshot("login_no_qq", snapshot.window)
                    raise LoginCredentialsError(
                        "未提供目标 QQ，拒绝在未校验填写状态时点击登录"
                    )
                ok, reason = self._verify_login_credentials(snapshot.window, qq)
                if not ok and fill_credentials is not None and not fill_attempted:
                    fill_attempted = True
                    logger.warning(
                        "登录前校验未通过（%s），回到登录页补填 QQ 后再校验", reason
                    )
                    try:
                        filled = bool(fill_credentials())
                    except Exception as exc:
                        self._save_failure_screenshot("login_fill_failed", snapshot.window)
                        raise LoginCredentialsError(
                            f"补填 QQ 失败：{exc}；已停止，未点击登录"
                        ) from exc
                    self._invalidate_frame()
                    if filled:
                        ok, reason = self._verify_login_credentials(snapshot.window, qq)
                if not ok:
                    self._save_failure_screenshot("login_credentials_unfilled", snapshot.window)
                    raise LoginCredentialsError(
                        f"登录前校验未通过：{reason}；已停止，未点击登录。"
                        "该账号失败，继续下一个账号"
                    )
                logger.info("登录前校验通过：%s（账号 %s）", reason, mask_qq(qq))
                if self._login_button_state(snapshot.window) == "busy":
                    login_clicked = True
                    login_click_at = time.monotonic()
                    logger.warning("登录按钮已是“登录中”，不重复点击，等待状态转移")
                    self._wait(POLL_NORMAL)
                    continue
                if self._click_login(snapshot.window):
                    login_clicked = True
                    login_click_at = time.monotonic()
                    logger.info(
                        "状态机：点击登录（第 1/1 次），等待登录提示/首页/游戏，超时 %.0fs",
                        self.login_transition_timeout,
                    )
                    self._wait(SCAN_INTERVAL)
                    continue
                if now - state_since > 30.0:
                    self._save_failure_screenshot("login_button_missing", snapshot.window)
                    raise StateMachineError(
                        "登录页未定位到“登录”按钮（模板与 OCR 均未命中），已停止，未盲点"
                    )
                logger.debug("登录按钮尚未定位，等待下一次识别（不盲点）")
            self._wait(POLL_NORMAL)

        self._save_failure_screenshot("state_timeout")
        raise StateMachineError(
            f"等待游戏窗口超时（{timeout:.0f}s），最后状态：{last_state or 'unknown'}；"
            "已保存失败截图"
        )


def plain(text: str) -> str:
    return "".join(str(text).split())
