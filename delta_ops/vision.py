"""计算机视觉：屏幕采集、模板匹配、截图保存。"""

from __future__ import annotations

import ctypes
import logging
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

try:
    import cv2
    import numpy as np
except Exception:  # pragma: no cover - 由依赖检查统一提示
    cv2 = None  # type: ignore[assignment]
    np = None  # type: ignore[assignment]

try:
    import mss
except Exception:  # pragma: no cover
    mss = None  # type: ignore[assignment]

try:
    from PIL import Image, ImageGrab
except Exception:  # pragma: no cover
    Image = None  # type: ignore[assignment]
    ImageGrab = None  # type: ignore[assignment]


class VisionError(RuntimeError):
    pass


logger = logging.getLogger("delta_ops")


def _is_black_frame(frame: "np.ndarray | None") -> bool:
    """PrintWindow 不支持的窗口常见表现：全黑或接近全黑。"""
    if frame is None or np is None or frame.size == 0:
        return True
    return float(frame.mean()) < 2.0 and int(frame.max()) < 12


def _is_uniform_frame(frame: "np.ndarray | None") -> bool:
    """整帧只有一种颜色：PrintWindow 常见失败表现（例如整块纯蓝/纯白）。"""
    if frame is None or np is None or frame.size == 0:
        return True
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return float(gray.std()) < 1.0


# 截图前处理游戏内日志浮窗，避免它污染识别画面。
# prepare 回调返回三态字符串：
# - "excluded"：浮窗已用 WDA_EXCLUDEFROMCAPTURE 排除出屏幕捕获，
#   mss/Pillow/PrintWindow 都抓不到它，截图前什么都不用做（首选）；
# - "hidden"：排除不可用，本次已把窗口真正隐藏，截图后必须 restore；
# - False/"none"：浮窗当前没显示，无需处理。
# 真隐藏/恢复会让 Qt 可见状态与 Win32 脱节、恢复后无 repaint，
# 曾导致遮罩进游戏后画面冻结在旧帧，因此只能作为回退路径。
CapturePrepareResult = str | bool
_capture_guards: list[tuple[Callable[[], CapturePrepareResult], Callable[[], None]]] = []
_capture_guard_lock = threading.Lock()


def register_capture_guard(
    prepare: Callable[[], CapturePrepareResult], restore: Callable[[], None]
) -> None:
    """注册截图前后的浮窗处理回调（见 _capture_guards 三态说明）。

    只有 prepare 返回 "hidden"（真隐藏）时，截图结束后才调用 restore；
    "excluded" 表示浮窗已被捕获排除，restore 不会被调用。
    """
    with _capture_guard_lock:
        if (prepare, restore) not in _capture_guards:
            _capture_guards.append((prepare, restore))


def _run_capture_guards(
    guards: list[tuple[Callable[[], CapturePrepareResult], Callable[[], None]]],
) -> tuple[list[Callable[[], None]], bool, bool]:
    """执行截图前回调。返回 (需恢复的回调, 浮窗是否不在画面中, 是否真隐藏过)。"""
    restore: list[Callable[[], None]] = []
    overlay_absent = False
    actually_hidden = False
    for prepare, show in guards:
        try:
            result = prepare()
        except Exception:
            continue
        if result == "hidden" or result is True:
            # True 兼容旧协议：真隐藏。
            restore.append(show)
            overlay_absent = True
            actually_hidden = True
        elif result == "excluded":
            overlay_absent = True
    return restore, overlay_absent, actually_hidden


def _restore_capture_guards(restore: list[Callable[[], None]]) -> None:
    for show in reversed(restore):
        try:
            show()
        except Exception:
            pass


@dataclass(frozen=True)
class Region:
    left: int
    top: int
    width: int
    height: int

    @classmethod
    def from_dict(cls, value: dict | None, fallback: "Region | None" = None) -> "Region":
        if not value:
            return fallback or Region(0, 0, 0, 0)
        return cls(
            int(value.get("left", 0)),
            int(value.get("top", 0)),
            max(1, int(value.get("width", 1))),
            max(1, int(value.get("height", 1))),
        )

    def to_dict(self) -> dict[str, int]:
        return {"left": self.left, "top": self.top, "width": self.width, "height": self.height}

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def bottom(self) -> int:
        return self.top + self.height


@dataclass
class CaptureResult:
    frame: "np.ndarray"
    region: Region
    timestamp: float
    frame_id: int = 0
    _gray: "np.ndarray | None" = field(default=None, repr=False, compare=False)

    @property
    def height(self) -> int:
        return int(self.frame.shape[0])

    @property
    def width(self) -> int:
        return int(self.frame.shape[1])

    @property
    def gray(self) -> "np.ndarray":
        """一帧只转一次灰度，供多个模板/差分判断复用。"""
        if self._gray is None:
            self._gray = cv2.cvtColor(self.frame, cv2.COLOR_BGR2GRAY)
        return self._gray


@dataclass
class Match:
    x: int
    y: int
    width: int
    height: int
    score: float
    scale: float = 1.0

    @property
    def center(self) -> tuple[int, int]:
        return self.x + self.width // 2, self.y + self.height // 2

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def bottom(self) -> int:
        return self.y + self.height


def _bgra_to_bgr(raw, width: int, height: int):
    arr = np.frombuffer(raw, dtype=np.uint8).reshape((height, width, 4))
    return arr[:, :, :3].copy()


class ScreenCapture:
    """线程内复用 mss 句柄，避免跨线程使用。"""

    def __init__(self, window_hwnd: int = 0) -> None:
        self._local = threading.local()
        self.window_hwnd = int(window_hwnd or 0)
        self._print_failures = 0
        self._print_disabled = False
        self._print_logged = False
        self._print_validated = False
        self._frame_seq = 0
        self.backend = "mss" if mss is not None else ("pillow" if ImageGrab is not None else "none")

    def _next_frame_id(self) -> int:
        self._frame_seq += 1
        return self._frame_seq

    def _sct(self):
        if mss is None:
            return None
        instance = getattr(self._local, "sct", None)
        if instance is None:
            instance = mss.mss()
            self._local.sct = instance
        return instance

    def _capture_screen(self, area: Region) -> tuple["np.ndarray", bool]:
        """mss/Pillow 屏幕截图。返回 (frame, 浮窗是否保证不在画面中)。

        浮窗被捕获排除（excluded）时不隐藏、不等待；只有回退到
        真隐藏时才等 DWM 移除窗口并在截图后恢复。
        """
        with _capture_guard_lock:
            guards = list(_capture_guards)
        restore, overlay_absent, actually_hidden = _run_capture_guards(guards)
        if actually_hidden:
            # 等 DWM 把窗口真正从合成画面里移除，否则 mss 仍可能抓到旧帧。
            try:
                ctypes.windll.dwmapi.DwmFlush()
            except Exception:
                pass
            time.sleep(0.03)
        try:
            if self.backend == "mss":
                sct = self._sct()
                monitor = {"left": area.left, "top": area.top, "width": area.width, "height": area.height}
                raw = sct.grab(monitor)
                frame = _bgra_to_bgr(raw.bgra, raw.width, raw.height)
            elif self.backend == "pillow":
                image = ImageGrab.grab(
                    bbox=(area.left, area.top, area.left + area.width, area.top + area.height),
                    all_screens=True,
                )
                frame = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)
            else:
                raise VisionError("没有可用的截图后端，请安装 mss 或 pillow")
        finally:
            _restore_capture_guards(restore)
        return frame, overlay_absent

    def capture(self, region: Region | None = None) -> CaptureResult:
        captured_at = time.monotonic()  # 帧龄基准：单调钟，抓取前打点
        if np is None or cv2 is None:
            raise VisionError("缺少 numpy/opencv-python，无法执行视觉识别")
        if region is not None and region.width > 0 and region.height > 0:
            area = region
        else:
            if mss is not None:
                sct = self._sct()
                monitor = sct.monitors[0]
                area = Region(monitor["left"], monitor["top"], monitor["width"], monitor["height"])
            else:
                from .windows import virtual_screen_rect

                x, y, w, h = virtual_screen_rect()
                area = Region(x, y, w, h)

        # 优先窗口截图：PrintWindow 只抓游戏窗口内容，不会带进悬浮窗。
        if self.window_hwnd and not self._print_disabled:
            try:
                from .window_capture import capture_client

                window_frame = capture_client(self.window_hwnd, area)
            except Exception as exc:
                logger.debug("PrintWindow 异常：%s", exc)
                window_frame = None
            if (
                window_frame is not None
                and not _is_black_frame(window_frame)
                and not _is_uniform_frame(window_frame)
            ):
                if not self._print_logged:
                    self._print_logged = True
                    logger.info("截图：已启用 PrintWindow 窗口截图（不会包含游戏内悬浮窗）")
                self._print_failures = 0
                if not self._print_validated:
                    # 首次验证：再截一张“浮窗不在画面中”的屏幕图对比。
                    # 浮窗被捕获排除时屏幕图天然不含浮窗，无需隐藏它；
                    # 排除不可用时才临时隐藏（回退路径，恢复后强制重绘）。
                    # PrintWindow 正常时两张图应基本一致；如果 PrintWindow 抓的是
                    # 整个屏幕，它会把浮窗也带进来，左下角差异会很大。
                    screen_frame, overlay_absent = self._capture_screen(area)
                    self._print_validated = True
                    if overlay_absent and screen_frame.shape == window_frame.shape:
                        height, width = window_frame.shape[:2]
                        y0, x0 = int(height * 0.65), 0
                        y1, x1 = height, int(width * 0.32)
                        a = window_frame[y0:y1, x0:x1].astype("int16")
                        b = screen_frame[y0:y1, x0:x1].astype("int16")
                        if a.size and b.size:
                            diff = float(np.abs(a - b).mean())
                            if diff > 8.0:
                                self._print_disabled = True
                                logger.warning(
                                    "PrintWindow 截图包含悬浮窗（左下角差异 %.1f），"
                                    "判定不支持窗口截图，回退屏幕截图",
                                    diff,
                                )
                                return CaptureResult(
                                    frame=screen_frame,
                                    region=area,
                                    timestamp=captured_at,
                                    frame_id=self._next_frame_id(),
                                )
                return CaptureResult(
                    frame=window_frame,
                    region=area,
                    timestamp=captured_at,
                    frame_id=self._next_frame_id(),
                )
            self._print_failures += 1
            if self._print_failures >= 3 and not self._print_disabled:
                self._print_disabled = True
                logger.warning(
                    "PrintWindow 连续失败，回退屏幕截图；截图瞬间会临时隐藏悬浮窗"
                )

        frame, _hidden = self._capture_screen(area)
        return CaptureResult(
            frame=frame,
            region=area,
            timestamp=captured_at,
            frame_id=self._next_frame_id(),
        )

    def close(self) -> None:
        sct = getattr(self._local, "sct", None)
        if sct is not None:
            try:
                sct.close()
            except Exception:
                pass
            self._local.sct = None


class TemplateMatcher:
    def __init__(self, template_dir: Path) -> None:
        self.template_dir = Path(template_dir)
        self._cache: dict[str, tuple[float, "np.ndarray", "np.ndarray"]] = {}
        # 缩放后的灰度模板缓存：key=(模板路径, 缩放)，避免热路径反复 resize。
        self._scaled_cache: dict[tuple[str, float], "np.ndarray"] = {}
        self._lock = threading.Lock()

    def template_file(self, name: str) -> Path:
        candidate = Path(name)
        if candidate.is_absolute():
            return candidate
        return self.template_dir / name

    def load_template(self, name: str) -> "np.ndarray":
        path = self.template_file(name)
        if not path.exists():
            raise VisionError(f"模板不存在：{name}")
        with self._lock:
            cached = self._cache.get(str(path))
            mtime = path.stat().st_mtime
            if cached and abs(cached[0] - mtime) < 0.001:
                return cached[1]
            # 模板文件变了，丢掉该模板的缩放缓存。
            for key in list(self._scaled_cache):
                if key[0] == str(path):
                    self._scaled_cache.pop(key, None)
            buffer = np.fromfile(str(path), dtype=np.uint8)
            image = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
            if image is None:
                raise VisionError(f"模板无法解码：{name}")
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            self._cache[str(path)] = (mtime, image, gray)
            return image

    def match(
        self,
        frame: "np.ndarray",
        template_name: str,
        threshold: float = 0.86,
        grayscale: bool = True,
        scales: Iterable[float] = (1.0,),
        region: Region | None = None,
        gray_frame: "np.ndarray | None" = None,
    ) -> Match | None:
        image = self.load_template(template_name)
        offset_x = offset_y = 0
        search = frame
        bounds = None
        if region is not None and region.width > 0 and region.height > 0:
            x1 = max(0, region.left)
            y1 = max(0, region.top)
            x2 = min(frame.shape[1], region.right)
            y2 = min(frame.shape[0], region.bottom)
            if x2 <= x1 or y2 <= y1:
                return None
            search = frame[y1:y2, x1:x2]
            offset_x, offset_y = x1, y1
            bounds = (y1, y2, x1, x2)

        if search.shape[0] < 3 or search.shape[1] < 3:
            return None
        path = str(self.template_file(template_name))
        gray_search = None
        if grayscale and gray_frame is not None and gray_frame.shape[:2] == frame.shape[:2]:
            if bounds is not None:
                y1, y2, x1, x2 = bounds
                gray_search = gray_frame[y1:y2, x1:x2]
            else:
                gray_search = gray_frame
        if gray_search is None:
            gray_search = cv2.cvtColor(search, cv2.COLOR_BGR2GRAY) if grayscale else search
        if grayscale:
            cached = self._cache.get(path)
            gray_template = cached[2] if cached is not None else cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        else:
            gray_template = image
        scale_list = [float(s) for s in scales]
        # 先按原始尺寸匹配；命中阈值就不再做缩放搜索（绝大多数页面/按钮都走这条快路）。
        ordered = ([1.0] if 1.0 in scale_list else []) + [s for s in scale_list if s != 1.0]

        for scale in ordered:
            if scale <= 0:
                continue
            tw = max(1, int(round(gray_template.shape[1] * scale)))
            th = max(1, int(round(gray_template.shape[0] * scale)))
            if tw > gray_search.shape[1] or th > gray_search.shape[0]:
                continue
            if scale == 1.0:
                sample = gray_template
            else:
                cache_key = (path, scale)
                sample = self._scaled_cache.get(cache_key)
                if sample is None:
                    sample = cv2.resize(gray_template, (tw, th), interpolation=cv2.INTER_AREA)
                    if len(self._scaled_cache) >= 64:
                        self._scaled_cache.pop(next(iter(self._scaled_cache)), None)
                    self._scaled_cache[cache_key] = sample
            result = cv2.matchTemplate(gray_search, sample, cv2.TM_CCOEFF_NORMED)
            _min_val, max_val, _min_loc, max_loc = cv2.minMaxLoc(result)
            if max_val >= threshold:
                return Match(
                    x=offset_x + int(max_loc[0]),
                    y=offset_y + int(max_loc[1]),
                    width=tw,
                    height=th,
                    score=float(max_val),
                    scale=float(scale),
                )
        return None

    def best_score(
        self,
        frame: "np.ndarray",
        template_name: str,
        grayscale: bool = True,
        scales: Iterable[float] = (1.0,),
        gray_frame: "np.ndarray | None" = None,
        region: Region | None = None,
    ) -> float:
        image = self.load_template(template_name)
        path = str(self.template_file(template_name))
        search = frame
        bounds = None
        if region is not None and region.width > 0 and region.height > 0:
            x1 = max(0, region.left); y1 = max(0, region.top)
            x2 = min(frame.shape[1], region.right); y2 = min(frame.shape[0], region.bottom)
            if x2 <= x1 or y2 <= y1:
                return 0.0
            search = frame[y1:y2, x1:x2]
            bounds = (y1, y2, x1, x2)
        if grayscale and gray_frame is not None and gray_frame.shape[:2] == frame.shape[:2]:
            gray_search = gray_frame[bounds[0]:bounds[1], bounds[2]:bounds[3]] if bounds else gray_frame
        else:
            gray_search = cv2.cvtColor(search, cv2.COLOR_BGR2GRAY) if grayscale else search
        if grayscale:
            cached = self._cache.get(path)
            gray_template = cached[2] if cached is not None else cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        else:
            gray_template = image
        best = 0.0
        for scale in scales:
            scale = float(scale)
            tw = max(1, int(round(gray_template.shape[1] * scale)))
            th = max(1, int(round(gray_template.shape[0] * scale)))
            if tw > gray_search.shape[1] or th > gray_search.shape[0]:
                continue
            if scale == 1.0:
                sample = gray_template
            else:
                cache_key = (path, scale)
                sample = self._scaled_cache.get(cache_key)
                if sample is None:
                    sample = cv2.resize(gray_template, (tw, th), interpolation=cv2.INTER_AREA)
                    if len(self._scaled_cache) >= 64:
                        self._scaled_cache.pop(next(iter(self._scaled_cache)), None)
                    self._scaled_cache[cache_key] = sample
            result = cv2.matchTemplate(gray_search, sample, cv2.TM_CCOEFF_NORMED)
            _min, max_val, _min_loc, _max_loc = cv2.minMaxLoc(result)
            best = max(best, float(max_val))
        return best


def save_frame(frame: "np.ndarray", path: Path) -> Path:
    if cv2 is None or np is None:
        raise VisionError("缺少 OpenCV")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ext = path.suffix.lower() or ".png"
    ok, encoded = cv2.imencode(ext, frame)
    if not ok:
        raise VisionError(f"截图编码失败：{path.name}")
    encoded.tofile(str(path))
    return path


