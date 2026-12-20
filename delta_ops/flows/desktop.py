"""桌面适配器：登录 → 进入游戏 → 进特勤处 → 四部门循环 → 退出。

真实执行需要管理员权限；只在点击“开始运行脚本”后调用。
"""

from __future__ import annotations

import logging
import subprocess
import time
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from ..constants import (
    CAPTURE_DIR,
    DATA_DIR,
    OCR_INTERVAL,
    POLL_NORMAL,
    TEMPLATE_DIR,
)
from ..action_guard import ActionBudget
from ..controller import Controller
from ..crafting import CraftStateStore, DEPARTMENT_NAMES, earliest_due
from ..crafting.models import STATUS_COMPLETED, STATUS_CRAFTING, STATUS_IDLE, STATUS_UNKNOWN
from ..crafting.cycle import CraftCycle
from ..crafting.delta_flow import DeltaCraftRunner
from ..crafting.window import find_game_window
from ..diagnostics.ocr import create_ocr_engine
from ..page_detector import PAGE_RULES, PageDetector
from ..logging_setup import mask_qq
from ..notifications import CycleOutcome
from ..ocr_rules import (
    TEXTS,
    bottom_tab,
    department as ocr_department,
    find_all,
    find_text,
    page_state,
    relative_top_stronghold,
    top_stronghold as ocr_top_stronghold,
)
from ..run_control import RunControl
from ..scenario import RunContext, load_bundle, validate_bundle
from ..scenario.executor import ScriptExecutor
from ..scenario.loader import load_yaml_file
from ..state_machine import (
    CONSENT_TEMPLATE,
    LOGIN_TEMPLATE,
    START_TEMPLATE,
    LauncherStateMachine,
)
from ..vision import Region, ScreenCapture, TemplateMatcher, VisionError, save_frame
from ..windows import client_area, find_window, focus_window, is_foreground, list_windows

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / "assets" / "regions" / "official_launcher.yaml"
STRONGHOLD_PROFILE = ROOT / "assets" / "regions" / "stronghold.yaml"

MODE_SCREEN_TEXTS = ("前往游玩", "全面战场", "黑潮爆破", "红鼠窝竞技场")
GAME_MENU_TEXTS = ("开始游戏", "仓库", "特战干员")
LOBBY_HINTS = MODE_SCREEN_TEXTS + GAME_MENU_TEXTS + ("烽火地带", "特勤处")
LOADING_TEXTS = ("正在初始化", "正在预加载", "正在加载", "初始化中", "加载中", "正在启动")
# 礼包/商城等弹窗；按空格关闭（用户真机确认）。
POPUP_TEXTS = ("礼包", "前往获取", "捆物包", "立即购买", "兑换", "公告", "继续")
# 账号观察期弹窗：进入游戏后、模式选择页前出现，要点“确定”而不是按空格。
OBSERVATION_MARKER = "观察期"
OBSERVATION_OK_TEXTS = ("确定", "确认", "我知道了", "知道了")
# 1920x1080 真机弹窗截取的“确定”按钮；缺失/未命中自动回退 OCR。
OBSERVATION_TEMPLATE = "game/observation_ok.png"
PAGE_LABELS = {
    "main": "主页面",
    "sub": "副页面特勤处",
    "mode": "模式选择页",
    "stronghold": "特勤处制造总览",
    "reward": "领取弹窗",
    "loading": "游戏加载中",
    "unknown": "未识别页面",
}


def _plain(text: str) -> str:
    return "".join(str(text).split())


def _center(block) -> tuple[int, int]:
    points = block.box
    return (
        int(sum(p[0] for p in points) / len(points)),
        int(sum(p[1] for p in points) / len(points)),
    )


class DesktopFlow:
    def __init__(
        self,
        launcher_path: str,
        *,
        allow_auto_consent: bool = True,
        control: RunControl | None = None,
    ) -> None:
        self.launcher_path = launcher_path
        self.allow_auto_consent = allow_auto_consent
        self.control = control or RunControl()
        self.store = CraftStateStore(DATA_DIR / "craft_state.json")
        self.matcher = TemplateMatcher(TEMPLATE_DIR)
        self._ocr = None
        self._warned_templates: set[str] = set()
        # 最近一轮四部门明细（停止/异常时 runner 也能取到部分明细）。
        self.last_department_reports: list = []
        # 动作预算：同一动作无画面转移时有上限，超限停报，杜绝无限傻点。
        self._budget = ActionBudget(
            {"space_popup": 3, "play": 3, "top_stronghold": 3,
             "sub_tab": 2, "hover_mode": 6, "observation": 2, "avatar_logout": 2},
            default_limit=3,
        )

    # ---------------------------------------------------------------- helpers
    def _ocr_engine(self):
        if self._ocr is None:
            self._ocr = create_ocr_engine(True)
        return self._ocr

    def _profile(self) -> dict:
        try:
            return load_yaml_file(STRONGHOLD_PROFILE) or {}
        except Exception:
            return {}

    def _match(self, frame, template: str, threshold: float = 0.8):
        try:
            return self.matcher.match(frame, template, threshold=threshold)
        except VisionError as exc:
            if template not in self._warned_templates:
                self._warned_templates.add(template)
                logger.warning("模板不可用，改用 OCR/坐标兜底：%s（%s）", template, exc)
            return None

    @staticmethod
    def _texts(engine, frame) -> list[str]:
        try:
            return [block.text for block in engine.read(frame)]
        except Exception:
            return []

    @staticmethod
    def _words_in_texts(texts, words: tuple[str, ...], max_extra: int = 2) -> str:
        values = [_plain(text) for text in texts]
        for word in words:
            for value in values:
                if value == word or (word in value and len(value) <= len(word) + max_extra):
                    return word
        return ""

    def _top_stronghold_block(self, blocks, shape):
        """制造特勤处：只接受屏幕上方导航里的“特勤处”。"""
        match = ocr_top_stronghold(blocks, shape)
        return match.block if match is not None else None

    def _top_nav_count(self, blocks, shape) -> int:
        matches = find_all(
            blocks,
            TEXTS["main_nav"],
            shape=shape,
            region=(0.0, 0.0, 1.0, 0.12),
            min_score=0.72,
        )
        return len({_plain(item.text) for item in matches})

    def _bottom_tab_text(self, blocks, shape) -> bool:
        """图二副页面底部有“Tab 开始游戏 / 表情”，主页面没有。"""
        return bottom_tab(blocks, shape) is not None

    @classmethod
    def _department_in(cls, blocks) -> str:
        match = ocr_department(blocks)
        return match.text if match is not None else ""

    @staticmethod
    def _popup_in(blocks) -> str:
        for block in blocks:
            value = _plain(block.text)
            if any(keyword in value for keyword in POPUP_TEXTS):
                return block.text
        return ""

    @staticmethod
    def _observation_marker(blocks) -> bool:
        return any(OBSERVATION_MARKER in _plain(getattr(block, "text", "")) for block in blocks)

    @staticmethod
    def _observation_confirm_block(blocks):
        """观察期弹窗：必须同时看到“观察期”和“确定”，避免误点普通弹窗。"""
        if not DesktopFlow._observation_marker(blocks):
            return None
        return find_text(blocks, OBSERVATION_OK_TEXTS, min_score=0.68)

    def _dismiss_observation(
        self, blocks, region: Region, hwnd: int, controller: Controller
    ) -> bool:
        """游戏内账号观察期弹窗：点 OCR 找到的“确定”。

        返回值 True 表示“这一帧是观察期弹窗”，调用方应 continue、不要继续当模式页处理；
        看到“观察期”但没认出“确定”时也会返回 True 并等待重试，绝不盲点。
        """
        if not self._observation_marker(blocks):
            return False
        block = self._observation_confirm_block(blocks)
        if block is None:
            logger.warning("检测到账号观察期弹窗，但未识别到“确定”按钮，等待重试")
            self.control.wait(1.0)
            return True
        self._budget.try_consume("observation", "观察期弹窗确定")
        logger.info("检测到账号观察期弹窗，点击「%s」", block.text)
        self._click_block(block, region, hwnd, controller, "观察期确定")
        self.control.wait(1.0)
        return True

    def _observation_template_match(self, frame):
        """观察期“确定”按钮模板：约 3~10ms，未命中再走 OCR。"""
        height, width = frame.shape[:2]
        region = Region(
            int(width * 0.30), int(height * 0.52),
            int(width * 0.40), int(height * 0.18),
        )
        try:
            return self.matcher.match(
                frame,
                OBSERVATION_TEMPLATE,
                threshold=0.82,
                scales=(0.9, 1.0, 1.1),
                region=region,
            )
        except VisionError as exc:
            if OBSERVATION_TEMPLATE not in self._warned_templates:
                self._warned_templates.add(OBSERVATION_TEMPLATE)
                logger.warning("观察期模板不可用，改用 OCR：%s（%s）", OBSERVATION_TEMPLATE, exc)
            return None

    def _click_observation_template(
        self, frame, region: Region, hwnd: int, controller: Controller
    ) -> bool:
        match = self._observation_template_match(frame)
        if match is None:
            return False
        self._budget.try_consume("observation", "观察期弹窗确定")
        logger.info("观察期弹窗：模板命中，点击确定")
        logger.debug("观察期模板得分=%.3f", match.score)
        self._click_point(
            region,
            hwnd,
            controller,
            int(match.x + match.width / 2),
            int(match.y + match.height / 2),
            "观察期确定（模板）",
        )
        self.control.wait(0.5)
        return True


    def _save_timeout(self, frame, tag: str) -> str:
        if frame is None:
            return ""
        path = CAPTURE_DIR / f"{tag}_{int(time.time())}.png"
        try:
            save_frame(frame, path)
            return str(path)
        except Exception:
            return ""

    def _click_block(self, block, region: Region, hwnd: int, controller: Controller, tag: str) -> None:
        x, y = _center(block)
        if not is_foreground(hwnd):
            focus_window(hwnd, settle=0.3)
        controller.click_at(region.left + x, region.top + y)
        logger.info("已点击%s「%s」(%d,%d)", tag, block.text, region.left + x, region.top + y)

    def _click_point(
        self, region: Region, hwnd: int, controller: Controller, x: int, y: int, tag: str
    ) -> None:
        """点击帧内像素坐标；坐标来自 OCR 文字/相对锚点，不来自固定配置。"""
        if not is_foreground(hwnd):
            focus_window(hwnd, settle=0.3)
        controller.click_at(region.left + x, region.top + y)
        logger.info("已点击%s（文字推算坐标 %d,%d）", tag, region.left + x, region.top + y)

    def _fast_template_page(self, frame, current: str | None = None) -> str:
        """用已有模板快速判定制造总览/主页面/副页面；命中时完全跳过 OCR。"""
        height, width = frame.shape[:2]
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)  # 一帧只转一次，4 个模板共用
        try:
            # 制造总览：技术中心图标最稳（现有模板实测 0.999）。
            if self.matcher.match(
                frame,
                "stronghold/departments/tech.png",
                threshold=0.90,
                scales=(0.9, 1.0, 1.1),
                region=Region(0, int(height * 0.15), int(width * 0.45), int(height * 0.40)),
                gray_frame=gray,
            ) is not None:
                return "stronghold"
            # 副页面：Tab 开始游戏；只在当前页是副页面时做，避免卖材料弹窗误触。
            if current in (None, "sub") and self.matcher.match(
                frame,
                "stronghold/start_game.png",
                threshold=0.78,
                scales=(0.85, 0.9, 1.0),
                region=Region(int(width * 0.22), int(height * 0.84), int(width * 0.56), int(height * 0.16)),
                gray_frame=gray,
            ) is not None:
                return "sub"
            # 模式选择页：左下角“前往游玩”。
            if self.matcher.match(
                frame,
                "mode/play.png",
                threshold=0.75,
                scales=(0.9, 1.0, 1.1),
                region=Region(0, int(height * 0.65), int(width * 0.45), int(height * 0.35)),
                gray_frame=gray,
            ) is not None:
                return "mode"
            # 主页面：顶部“特勤处”模板；制造总览也共享这个文字，所以放在 tech 之后。
            if self.matcher.match(
                frame,
                "stronghold/stronghold_marker.png",
                threshold=0.84,
                scales=(0.9, 1.0, 1.1),
                region=Region(0, 0, width, int(height * 0.10)),
                gray_frame=gray,
            ) is not None:
                return "main"
        except Exception:
            return ""
        return ""

    def _launcher_page(self) -> str:
        """识别启动器当前页面：login / home / consent / none。

        启动器可能同时存在首页和登录窗口，所以扫描所有 TWINCONTROL 窗口，
        登录/登录提示优先于首页。
        """
        # 先扫完所有窗口再按 consent > login > home 定优先级：
        # 首页模板先命中不能掩盖另一个窗口的登录页/登录提示。
        found: set[str] = set()
        for window in list_windows():
            if "三角洲行动" not in (window.title or ""):
                continue
            if "TWINCONTROL" not in (window.class_name or ""):
                continue
            area = client_area(window.hwnd)
            if area is None:
                continue
            capture = ScreenCapture(window.hwnd)
            try:
                frame = capture.capture(Region(area.x, area.y, area.width, area.height)).frame
                # 模板优先：登录提示/首页/登录页各一张按钮模板，命中就不跑整窗 OCR。
                if self._match(frame, CONSENT_TEMPLATE, 0.78) is not None:
                    found.add("consent")
                    continue
                if self._match(frame, LOGIN_TEMPLATE, 0.78) is not None:
                    found.add("login")
                    continue
                if self._match(frame, START_TEMPLATE, 0.78) is not None:
                    found.add("home")
                    continue
                texts = " ".join(self._texts(self._ocr_engine(), frame))
            except Exception:
                continue
            finally:
                capture.close()
            if any(word in texts for word in ("登录提示", "阅读并同意", "阅读并勾选同意")):
                found.add("consent")
            elif any(word in texts for word in ("密码登录", "快速安全登录", "QQ登录", "扫码登录")):
                found.add("login")
            elif any(word in texts for word in ("开始游戏", "进入游戏", "更新游戏", "立即更新", "下载更新")):
                found.add("home")
        for page in ("consent", "login", "home"):
            if page in found:
                return page
        return "none"

    def _switch_launcher_account(self) -> bool:
        """启动器首页：点右上角账号头像，等密码登录页；支持菜单里的“退出登录”。"""
        window = find_window("三角洲行动")
        if window is None or "TWINCONTROL" not in (window.class_name or ""):
            return False
        area = client_area(window.hwnd)
        if area is None:
            return False
        region = Region(area.x, area.y, area.width, area.height)
        profile = load_yaml_file(PROFILE) or {}
        point = profile.get("avatar_point") or [0.770, 0.262]
        controller = Controller()
        if not is_foreground(window.hwnd):
            focus_window(window.hwnd, settle=0.3)
        x = region.left + int(float(point[0]) * region.width)
        y = region.top + int(float(point[1]) * region.height)
        controller.click_at(x, y)
        logger.warning("切号：头像无 OCR/模板定位，按配置比例点击右上角头像 (%d,%d)，失败将回退完整重启", x, y)
        self.control.wait(2.0)
        if self._launcher_page() == "login":
            return True
        # 有些版本点头像会先弹账号菜单，再点“退出登录/切换账号”。
        capture = ScreenCapture(window.hwnd)
        try:
            for _ in range(3):
                frame = capture.capture(region).frame
                try:
                    blocks = list(self._ocr_engine().read(frame))
                except Exception:
                    blocks = []
                block = find_text(
                    blocks,
                    ("退出登录", "切换账号", "登出", "退出当前账号"),
                    shape=frame.shape,
                    min_score=0.70,
                )
                if block is not None:
                    self._budget.try_consume("avatar_logout", "退出登录")
                    logger.info("切号：点击「%s」", block.text)
                    controller.click_at(region.left + block.center[0], region.top + block.center[1])
                    self.control.wait(2.0)
                    if self._launcher_page() == "login":
                        return True
                else:
                    self.control.wait(1.0)
        finally:
            capture.close()
        return self._launcher_page() == "login"


    # ---------------------------------------------------------------- login
    def login(self, qq: str, *, switching: bool = False) -> None:
        # 先看启动器页面：密码登录页必须优先输入当前账号 QQ，
        # 即使游戏窗口还没完全销毁，也不能直接跳过登录。
        launcher_page = self._launcher_page()
        logger.info("启动器页面识别：%s", {
            "login": "密码登录页",
            "home": "启动器首页",
            "consent": "登录提示",
            "none": "未找到启动器",
        }.get(launcher_page, launcher_page))
        game_running = find_game_window() is not None
        if launcher_page == "none" and game_running and not switching:
            logger.info("识别到游戏已运行，跳过启动器登录，直接进入游戏内页面识别")
            return
        if switching and game_running and launcher_page == "none":
            logger.info("切号时游戏仍在运行，关闭游戏后走完整登录")
        bundle = load_bundle(ROOT / "scenarios")
        report = validate_bundle(bundle, TEMPLATE_DIR)
        if not report.ok:
            raise RuntimeError("登录脚本校验失败")
        executor = ScriptExecutor(
            bundle,
            TEMPLATE_DIR,
            PROFILE,
            dry_run=False,
            control=self.control,
            ocr=self._ocr_engine(),
        )
        context = RunContext(
            account={"label": f"账号 {mask_qq(qq)}", "qq": qq},
            config={
                "launcher_path": self.launcher_path,
                "allow_auto_consent": self.allow_auto_consent,
            },
            dry_run=False,
        )
        def fill_credentials() -> bool:
            """回到登录页时补填 QQ 并等密码回填（consent 路径/复核失败时）。"""
            logger.info("补填：运行登录切换脚本填入 QQ 并等待密码回填")
            fill_result = executor.run_script("login_switch", context)
            if not fill_result.ok:
                logger.error("补填 QQ 失败：%s", fill_result.summary())
            return fill_result.ok

        def run_machine(*, verified: bool) -> None:
            machine = LauncherStateMachine(control=self.control, ocr=self._ocr_engine())
            try:
                machine.run_until_game(
                    timeout=180.0,
                    qq=qq,
                    credentials_verified=verified,
                    fill_credentials=fill_credentials,
                )
            finally:
                machine.capture.close()

        if launcher_page == "home" and switching:
            logger.info("切号：启动器在首页，先点右上角账号头像退出登录")
            if self._switch_launcher_account():
                logger.info("切号：已回到密码登录页")
                launcher_page = "login"
            else:
                logger.warning("切号：账号头像/退出登录未成功，回退完整启动流程")
                result = executor.run_script("login_official", context)
                if not result.ok:
                    raise RuntimeError(result.summary())
                run_machine(verified=True)
                return
        if launcher_page == "home":
            logger.info("启动器已在首页（已登录），直接开始游戏；若回到登录页将补填并校验后再点登录")
            run_machine(verified=True)
            return
        if launcher_page == "consent":
            # 不能裸点：先处理登录提示，回到登录页后补填 QQ、校验密码框，
            # 状态机确认填好才点击登录（只点一次）。
            logger.info("启动器在登录提示页：处理提示后回到登录页补填并校验，再点击登录")
            run_machine(verified=False)
            return

        reuse = launcher_page == "login"
        script_name = "login_switch" if reuse else "login_official"
        if reuse:
            logger.info("检测到启动器登录窗口，输入当前账号 QQ（不重启启动器）")
        result = executor.run_script(script_name, context)
        if reuse and not result.ok:
            # QQ 校验失败（已重试2次）/密码没有回填成功：用户决定该账号
            # 直接失败跳下一个，不回退完整流程再试。
            joined = " ".join(result.errors)
            if "QQ 校验失败" in joined or "密码没有回填成功" in joined:
                raise RuntimeError(result.summary())
            logger.warning("复用启动器登录窗口失败，回退到完整启动流程")
            result = executor.run_script("login_official", context)
        if not result.ok and any("launch_launcher" in error for error in result.errors):
            logger.warning("官方启动器启动失败，清理残留进程后重试一次")
            subprocess.run(
                ["taskkill", "/F", "/T", "/IM", "delta_force_launcher.exe"],
                capture_output=True,
                text=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            self.control.wait(5.0)
            result = executor.run_script("login_official", context)
        if not result.ok:
            raise RuntimeError(result.summary())
        # 登录脚本已填 QQ 并校验密码回填；状态机点登录前仍会复核。
        # 登录提示、验证码、开始游戏、游戏加载都可能超过 1 分钟；
        # 给足 3 分钟，期间仍可随时停止。
        run_machine(verified=True)

    def _mode_title_ok(self, engine, frame, rect) -> bool:
        if frame is None or engine is None or not getattr(engine, "available", False):
            return False
        height, width = frame.shape[:2]
        left, top, w, h = (float(value) for value in rect)
        crop = frame[
            int(top * height) : int((top + h) * height),
            int(left * width) : int((left + w) * width),
        ]
        if crop.size == 0:
            return False
        try:
            texts = " ".join(block.text for block in engine.read(crop))
        except Exception:
            return False
        return "烽火地带" in texts

    def _hover_mode_card(
        self,
        engine,
        frame,
        capture,
        region: Region,
        hwnd: int,
        controller: Controller,
        title_rect,
        attempts: int = 3,
        blocks=None,
    ) -> bool:
        """只按 OCR 找到的“烽火地带”文字悬停，不再用固定卡片坐标。"""
        if blocks is None:
            try:
                blocks = engine.read(frame)
            except Exception:
                blocks = []
        matches = find_all(
            blocks,
            TEXTS["mode_card"],
            shape=frame.shape,
            region=(0.18, 0.68, 0.30, 0.30),
            min_score=0.70,
        )
        if not matches:
            logger.warning("模式页未识别到“烽火地带”文字，等待下一次重试")
            return False
        base_x, base_y = matches[0].center
        if not is_foreground(hwnd):
            focus_window(hwnd, settle=0.25)
        for index in range(max(1, attempts)):
            x = base_x + index * 18
            controller.move_to(region.left + x, region.top + base_y, 0.3)
            self.control.wait(0.2)
            fresh = capture.capture(region).frame
            if self._mode_title_ok(engine, fresh, title_rect):
                logger.info("悬停“烽火地带”文字成功，左上角标题校验通过")
                return True
        logger.warning("悬停“烽火地带”文字后，左上角标题仍未变成烽火地带")
        return False

    # ---------------------------------------------------------------- lobby
    def enter_game(self, timeout: float = 120.0, ready_timeout: float = 90.0) -> None:
        """实时识别游戏阶段：加载 → 弹窗 → 大厅/菜单/模式选择 → 特勤处。

        加载期间不按 Tab、不点卡片；礼包弹窗按空格；正常菜单点“开始游戏”；
        模式选择页点“前往游玩”（OCR 失败时点第一张“烽火地带”卡片）。
        """
        window = find_game_window()
        if window is None:
            raise RuntimeError("未找到游戏窗口")
        area = client_area(window.hwnd)
        if area is None:
            raise RuntimeError("游戏客户区无效")
        if not is_foreground(window.hwnd):
            focus_window(window.hwnd, settle=0.3)
        controller = Controller()
        region = Region(area.x, area.y, area.width, area.height)
        capture = ScreenCapture(window.hwnd)
        engine = self._ocr_engine()
        self._budget.reset()
        logger.info("===== 进入游戏阶段：等待加载/处理弹窗/导航特勤处 =====")
        profile = self._profile().get("enter_game") or {}
        mode_title = profile.get("mode_title") or [0.030, 0.150, 0.230, 0.110]
        last_frame = None
        try:
            # 1) 等游戏真正加载完成；加载期间只处理礼包弹窗，不按 Tab。
            started = time.monotonic()
            ready_deadline = started + max(15.0, ready_timeout)
            stable = 0
            previous = None
            ready = False
            last_ocr_at = 0.0
            while time.monotonic() < ready_deadline:
                round_started = time.monotonic()
                self.control.checkpoint()
                frame = capture.capture(region).frame
                last_frame = frame
                if frame is None or float(frame.mean()) < 12.0:
                    stable = 0
                    previous = None
                    self.control.wait_round_time(round_started, POLL_NORMAL)
                    continue
                # 观察期弹窗优先走模板（约 3~10ms），避免这一帧再跑整屏 OCR。
                if self._click_observation_template(frame, region, window.hwnd, controller):
                    continue
                # 模式页/主页面/副页面/制造总览已有模板：命中即判定加载完成，跳过 OCR。
                template_page = self._fast_template_page(frame)
                if template_page:
                    logger.info("游戏页面已加载（模板：%s）", PAGE_LABELS.get(template_page, template_page))
                    ready = True
                    break
                small = frame[::8, ::8].astype("int16")
                now = time.monotonic()
                # OCR 只每 0.8 秒跑一次；中间用模板/稳定度快速轮询。
                if engine.available and now - last_ocr_at >= OCR_INTERVAL:
                    last_ocr_at = now
                    blocks = engine.read(frame)
                    texts = [block.text for block in blocks]
                    if self._dismiss_observation(blocks, region, window.hwnd, controller):
                        continue
                    if self._popup_in(blocks):
                        logger.info("检测到礼包弹窗，按空格关闭，视为游戏已加载")
                        self._budget.try_consume("space_popup", "礼包弹窗空格")
                        controller.press("space")
                        self.control.wait(1.0)
                        ready = True
                        break
                    if self._words_in_texts(texts, LOADING_TEXTS, max_extra=4):
                        stable = 0
                        previous = None
                        self.control.wait_round_time(round_started, POLL_NORMAL)
                        continue
                    if self._words_in_texts(texts, LOBBY_HINTS, max_extra=4):
                        logger.info("游戏大厅/菜单已加载")
                        ready = True
                        break
                if now - started >= 15.0:
                    if previous is not None and previous.shape == small.shape:
                        diff = float(np.abs(small - previous).mean())
                    else:
                        diff = 999.0
                    stable = stable + 1 if diff < 1.5 else 0
                    # 0.2 秒轮询下 8 次约 1.6 秒，避免比原来的 3 秒更早误判加载完成。
                    if stable >= 8:
                        logger.info("游戏画面已稳定，按加载完成处理")
                        ready = True
                        break
                previous = small
                self.control.wait_round_time(round_started, POLL_NORMAL)
            if not ready:
                path = self._save_timeout(last_frame, "game_load_timeout")
                if engine.available and last_frame is not None:
                    logger.info("等待游戏加载超时，当前 OCR：%s", " | ".join(self._texts(engine, last_frame)[:25]))
                raise RuntimeError(f"等待游戏加载超时（{int(ready_timeout)} 秒）；截图：{path or 'captures/'}")

            # 2) 关闭残留礼包弹窗。
            for _ in range(3):
                self.control.checkpoint()
                frame = capture.capture(region).frame
                last_frame = frame
                if self._click_observation_template(frame, region, window.hwnd, controller):
                    continue
                blocks = engine.read(frame) if engine.available else []
                if self._dismiss_observation(blocks, region, window.hwnd, controller):
                    continue
                if not self._popup_in(blocks):
                    break
                logger.info("关闭礼包弹窗")
                self._budget.try_consume("space_popup", "礼包弹窗空格")
                controller.press("space")
                self.control.wait(0.2)

            # 3) 实时阶段识别与动作。
            deadline = time.monotonic() + max(15.0, timeout)
            last_tab = 0.0
            last_sub_tab = 0.0
            last_card = 0.0
            last_play = 0.0
            last_page = ""
            detector = PageDetector()
            while time.monotonic() < deadline:
                self.control.checkpoint()
                frame = capture.capture(region).frame
                last_frame = frame
                if frame is None or float(frame.mean()) < 12.0:
                    self.control.wait(1.0)
                    continue
                # 模板优先：制造总览/主页面/副页面可完全跳过 OCR。
                template_page = self._fast_template_page(frame, detector.current)
                if template_page:
                    page = template_page
                    detected = None
                    blocks = []
                    texts = []
                else:
                    # 第一次整屏识别确定当前页；之后只检查当前页面身份证。
                    detected = (
                        detector.check_current(frame, engine)
                        if engine.available and detector.current
                        else None
                    )
                    page = detected.page if detected is not None else "unknown"
                    blocks = []
                    texts = []

                if template_page:
                    detector.remember(page)
                elif page == "unknown":
                    blocks = engine.read(frame) if engine.available else []
                    texts = [block.text for block in blocks]
                    if self._dismiss_observation(blocks, region, window.hwnd, controller):
                        continue
                    if self._popup_in(blocks):
                        logger.info("出现弹窗，按空格关闭")
                        self._budget.try_consume("space_popup", "弹窗空格")
                        controller.press("space")
                        self.control.wait(0.2)
                        continue
                    if self._words_in_texts(texts, LOADING_TEXTS, max_extra=4):
                        page = "loading"
                    else:
                        fallback = page_state(blocks, frame.shape)
                        if fallback != "unknown":
                            page = fallback
                    detector.remember(page)

                if page != last_page:
                    logger.info("页面识别：%s", PAGE_LABELS.get(page, page))
                    if page in ("main", "sub", "stronghold"):
                        self._budget.reset()  # 前进状态转移才清零，防页面抖动绕过上限
                    last_page = page
                if page == "loading":
                    self.control.wait(0.2)
                    continue
                if page == "reward":
                    logger.info("检测到领取提示，按空格继续")
                    self._budget.try_consume("space_popup", "领取提示空格")
                    controller.press("space")
                    self.control.wait(0.2)
                    continue

                if page == "stronghold":
                    label = detected.text if detected is not None else "部门"
                    logger.info("已进入特勤处：识别到「%s」", label)
                    return

                if page == "mode" and not blocks:
                    # 弹窗正文也含“烽火地带/黑潮爆破”等模式名，先确认没有观察期弹窗，
                    # 否则会被误判成模式页并去点“前往游玩”。
                    blocks = engine.read(frame) if engine.available else []
                    if self._dismiss_observation(blocks, region, window.hwnd, controller):
                        continue
                    blocks = detector.blocks(frame, PAGE_RULES["mode"].region, engine)
                # 模式页的“前往游玩”在左下角，不能排除左侧；聊天页不会把它当模式页。
                play = find_text(blocks, TEXTS["play"]) if blocks else None
                if page == "mode":
                    now = time.monotonic()
                    # 模式卡片只能悬停预览，不能点击；先确认左上角标题是烽火地带。
                    if not self._mode_title_ok(engine, frame, mode_title):
                        if now - last_card > 1.2:
                            logger.info("模式选择页：按 OCR 找到的“烽火地带”文字悬停（不点击）")
                            self._budget.try_consume("hover_mode", "悬停烽火地带")
                            self._hover_mode_card(
                                engine, frame, capture, region, window.hwnd, controller, mode_title, blocks=blocks
                            )
                            last_card = now
                        else:
                            self.control.wait(0.2)
                        continue
                    if play is not None:
                        if now - last_play < 1.5:
                            self.control.wait(0.6)
                            continue
                        debug = self._save_timeout(frame, "enter_game_click")
                        if debug:
                            logger.info("点击“前往游玩”前截图：%s", debug)
                        attempt = self._budget.try_consume("play", "前往游玩")
                        logger.info("模式页验证通过（标题烽火地带），点击前往游玩（第 %d/3 次）", attempt)
                        self._click_block(
                            play.block, region, window.hwnd, controller, "前往游玩"
                        )
                        last_play = now
                        self.control.wait(0.2)
                        continue
                    # 标题正确但 OCR 没读到“前往游玩”：重新悬停并等待，不再盲点。
                    logger.warning("模式页标题正确，但未识别到“前往游玩”文字，继续等待")
                    self._budget.try_consume("hover_mode", "悬停烽火地带")
                    self._hover_mode_card(
                        engine, frame, capture, region, window.hwnd, controller, mode_title, blocks=blocks
                    )
                    last_card = now
                    self.control.wait(1.0)
                    continue

                if page == "main" and not blocks:
                    blocks = detector.blocks(frame, (0.0, 0.0, 1.0, 0.10), engine)
                top_stronghold = self._top_stronghold_block(blocks, frame.shape) if blocks else None
                top_nav_count = self._top_nav_count(blocks, frame.shape) if blocks else 0
                main_page = page == "main" or top_stronghold is not None or top_nav_count >= 2
                sub_page = not main_page and (page == "sub" or (blocks and self._bottom_tab_text(blocks, frame.shape)))

                if main_page:
                    # 主页面：点击 OCR 找到的顶部“特勤处”；OCR 漏字时用
                    # “交易行/部门 → 改枪台”两个相邻文字推中间位置，仍不写死坐标。
                    now = time.monotonic()
                    if now - last_tab > 2.0:
                        relative = None
                        if top_stronghold is None:
                            relative = relative_top_stronghold(blocks, frame.shape)
                        self._budget.try_consume("top_stronghold", "顶部特勤处")
                        if top_stronghold is not None:
                            logger.info("主页面：点击顶部「特勤处」（制造特勤处）")
                            self._click_block(
                                top_stronghold, region, window.hwnd, controller, "制造特勤处"
                            )
                        elif relative is not None:
                            logger.info("主页面：用相邻导航文字推算顶部“特勤处”位置")
                            self._click_point(
                                region,
                                window.hwnd,
                                controller,
                                relative[0],
                                relative[1],
                                "制造特勤处（相邻锚点）",
                            )
                        else:
                            logger.warning(
                                "主页面：未识别到顶部“特勤处”，也不足以推算位置；等待重试"
                            )
                            self.control.wait(0.2)
                            continue
                        last_tab = now
                        self.control.wait(0.2)
                    else:
                        self.control.wait(0.2)
                    continue

                if sub_page:
                    # 副页面特勤处：底部“Tab 开始游戏”，按一下 Tab 回主页面。
                    now = time.monotonic()
                    if now - last_sub_tab > 2.0:
                        self._budget.try_consume("sub_tab", "副页面 Tab")
                        logger.info("副页面特勤处：按 Tab 回主页面")
                        controller.press("tab")
                        last_sub_tab = now
                        self.control.wait(0.2)
                    else:
                        self.control.wait(0.2)
                    continue

                # 没有识别到主/副/模式/部门：可能还在加载，等待，不乱按 Tab。
                self.control.wait(1.0)

            # 超时不盲点：保存现场，让上层记录失败并切下一个账号。
            path = self._save_timeout(last_frame, "game_stage_timeout")
            if engine.available and last_frame is not None:
                logger.info("游戏内导航超时，当前 OCR：%s", " | ".join(self._texts(engine, last_frame)[:25]))
            raise RuntimeError(f"游戏内导航超时（{timeout:.0f} 秒）；截图：{path or 'captures/'}")
        finally:
            capture.close()
    # ---------------------------------------------------------------- stronghold
    def enter_stronghold(self, timeout: float = 60.0) -> None:
        """点击“进入游戏”后，看到任一部门名称即认为已进入特勤处。"""
        window = find_game_window()
        if window is None:
            raise RuntimeError("未找到游戏窗口")
        if not is_foreground(window.hwnd):
            focus_window(window.hwnd, settle=0.3)
        controller = Controller()
        area = client_area(window.hwnd)
        if area is None:
            raise RuntimeError("游戏客户区无效")
        region = Region(area.x, area.y, area.width, area.height)
        capture = ScreenCapture(window.hwnd)
        engine = self._ocr_engine()
        last_frame = None
        last_ocr_at = 0.0
        try:
            deadline = time.monotonic() + max(1.0, timeout)
            while time.monotonic() < deadline:
                round_started = time.monotonic()
                self.control.checkpoint()
                frame = capture.capture(region).frame
                last_frame = frame
                # 技术中心模板命中即已进入总览，省掉每 0.2 秒一次的整屏 OCR。
                try:
                    height, width = frame.shape[:2]
                    tech = self.matcher.match(
                        frame,
                        "stronghold/departments/tech.png",
                        threshold=0.90,
                        scales=(0.9, 1.0, 1.1),
                        region=Region(
                            0, int(height * 0.15),
                            int(width * 0.45), int(height * 0.40),
                        ),
                    )
                except VisionError:
                    tech = None
                if tech is not None:
                    logger.info("已进入特勤处：模板命中技术中心")
                    return
                now = time.monotonic()
                if engine.available and now - last_ocr_at >= OCR_INTERVAL:
                    last_ocr_at = now
                    blocks = engine.read(frame)
                    department = self._department_in(blocks)
                    if department:
                        logger.info("已进入特勤处：识别到「%s」", department)
                        return
                    if self._popup_in(blocks):
                        logger.info("出现弹窗，按空格关闭")
                        self._budget.try_consume("space_popup", "弹窗空格")
                        controller.press("space")
                        self.control.wait(1.0)
                        continue
                # 不再点击任何“特勤处”文字：下方那个入口是错误页面。
                self.control.wait_round_time(round_started, POLL_NORMAL)
        finally:
            capture.close()
        path = self._save_timeout(last_frame, "stronghold_timeout")
        if engine.available and last_frame is not None:
            logger.info("未进入特勤处，当前 OCR：%s", " | ".join(self._texts(engine, last_frame)[:25]))
        raise RuntimeError(f"未进入特勤处页面（截图：{path or 'captures/'}）")

    # ---------------------------------------------------------------- cycle
    def cycle(
        self,
        account_label: str,
        *,
        item_provider: Callable[[str], str] | None = None,
        item_consumer: Callable[[str], None] | None = None,
        control: RunControl | None = None,
    ):
        state = self.store.load(account_label)
        runner = DeltaCraftRunner.from_desktop(
            state,
            dry_run=False,
            control=control or self.control,
            ocr=self._ocr_engine(),
        )
        cycle = None
        try:
            cycle = CraftCycle(
                state,
                runner,
                control=control or self.control,
                item_provider=item_provider,
                item_consumer=item_consumer,
            )
            cycle.run(execute=True)
            reports = cycle.department_reports
            self._verify_all_crafting(runner, item_provider, reports, state=state, item_consumer=item_consumer)
        finally:
            if cycle is not None:
                self.last_department_reports = cycle.department_reports
            runner.close()
        self.store.save(account_label, state)
        # 补造/复查后以最终状态为准刷新明细。
        for report in reports:
            department_state = state.get(report.department)
            report.status = department_state.status
            report.remaining_seconds = department_state.remaining_seconds
            report.due_at = department_state.due_at
        return CycleOutcome(
            due_at=earliest_due(state.departments), departments=reports
        )

    def _verify_all_crafting(self, runner, item_provider, reports=None, *, state=None, item_consumer=None) -> None:
        """一轮制造后检查四部门：仍空闲/待领取的，再补一次。

        补造成功与 CraftCycle 主路径一致：写入制造中状态（含剩余时间），
        真正新开工（crafted）时扣减物品队列；失败写入 unknown+原因。
        """
        try:
            if not runner.is_dashboard():
                runner.return_to_overview()
            detected = runner.scan_overview()
        except Exception as exc:
            logger.warning("制造后检查失败：%s", exc)
            return
        if not detected or all(status == "unknown" for status, _ in detected.values()):
            logger.warning("制造后检查：未识别到四部门状态，跳过")
            return

        def pending():
            return [
                key
                for key, (status, _remaining) in detected.items()
                if status in (STATUS_IDLE, STATUS_COMPLETED)
            ]

        waiting = pending()
        if not waiting:
            logger.info("制造后检查：四部门均无空闲")
            return
        names = "、".join(DEPARTMENT_NAMES.get(key, key) for key in waiting)
        logger.warning("制造后检查：%s 仍空闲/待领取，补一次制造", names)
        by_department = {report.department: report for report in (reports or [])}
        for key in waiting:
            item = item_provider(key) if item_provider else ""
            try:
                result = runner.start_department(key, item)
            except Exception as exc:
                logger.warning("%s 补制造失败：%s", DEPARTMENT_NAMES.get(key, key), exc)
                if state is not None:
                    state.set_status(key, STATUS_UNKNOWN, error=f"补制造失败：{exc}")
                report = by_department.get(key)
                if report is not None:
                    report.action = "failed"
                    report.error = f"补制造失败：{exc}"
                continue
            report = by_department.get(key)
            if report is not None:
                report.action = getattr(result, "action", "") or report.action
                report.item = getattr(result, "item", "") or item or report.item
                report.error = getattr(result, "error", "") or ""
            if result.ok:
                if state is not None:
                    remaining = getattr(result, "remaining_seconds", None)
                    state.set_status(
                        key,
                        STATUS_CRAFTING,
                        remaining_seconds=remaining
                        or CraftCycle.DURATIONS.get(key, 8 * 3600),
                        confidence=0.9,
                    )
                if getattr(result, "crafted", True) and item_consumer is not None:
                    try:
                        item_consumer(key)
                    except Exception as exc:
                        logger.warning("物品队列扣减失败：%s", exc)
            else:
                logger.warning("%s 补制造未成功", DEPARTMENT_NAMES.get(key, key))
                if state is not None:
                    state.set_status(
                        key,
                        STATUS_UNKNOWN,
                        error=getattr(result, "error", "") or "补制造未确认开始制造",
                    )
            self.control.wait(0.2)
        try:
            detected = runner.scan_overview()
        except Exception:
            return
        remaining = [
            key
            for key, (status, _remaining) in detected.items()
            if status in (STATUS_IDLE, STATUS_COMPLETED)
        ]
        if remaining:
            logger.warning(
                "制造后检查：仍有部门未开工：%s",
                "、".join(DEPARTMENT_NAMES.get(key, key) for key in remaining),
            )
        else:
            logger.info("制造后检查：四部门均已开工/无空闲")


    def close_launcher(self) -> None:
        """验证码时关掉启动器（用户决定：跳过该账号继续下一个）。"""
        logger.warning("关闭启动器进程（验证码跳号）")
        subprocess.run(
            ["taskkill", "/F", "/T", "/IM", "delta_force_launcher.exe"],
            capture_output=True,
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.control.wait(2.0)
        logger.info("启动器已关闭，继续下一个账号")

    def logout(self) -> None:
        """退出游戏：taskkill 后验证游戏窗口消失；未消失只重试一次并停报日志。

        旧版退出曾反复点击“开始游戏”当退出（2026-11-29 日志实锤），
        现在退出不做任何界面点击，只杀进程并验证结果。
        """
        started = time.monotonic()
        logger.info("===== 退出阶段：结束游戏进程（启动器保留）=====")
        for attempt in (1, 2):
            subprocess.run(
                ["taskkill", "/F", "/IM", "DeltaForceClient-Win64-Shipping.exe"],
                capture_output=True,
                text=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            deadline = time.monotonic() + 10.0
            while time.monotonic() < deadline:
                if find_game_window() is None:
                    logger.info(
                        "退出验证通过：游戏窗口已消失（第 %d 次，用时 %.1fs）",
                        attempt, time.monotonic() - started,
                    )
                    return
                self.control.wait(0.5)
            logger.warning("退出第 %d 次后游戏窗口仍存在", attempt)
        logger.error("退出失败：两次 taskkill 后游戏窗口仍存在，已停止重试，请手动关闭游戏")
