"""计算机视觉：屏幕采集、模板匹配、截图保存。"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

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


def dependencies_ok() -> tuple[bool, str]:
    missing = []
    if np is None:
        missing.append("numpy")
    if cv2 is None:
        missing.append("opencv-python")
    if Image is None:
        missing.append("pillow")
    if missing:
        return False, "缺少依赖：" + "、".join(missing)
    return True, ""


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

    @property
    def height(self) -> int:
        return int(self.frame.shape[0])

    @property
    def width(self) -> int:
        return int(self.frame.shape[1])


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

    def __init__(self) -> None:
        self._local = threading.local()
        self.backend = "mss" if mss is not None else ("pillow" if ImageGrab is not None else "none")

    def _sct(self):
        if mss is None:
            return None
        instance = getattr(self._local, "sct", None)
        if instance is None:
            instance = mss.mss()
            self._local.sct = instance
        return instance

    def capture(self, region: Region | None = None) -> CaptureResult:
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
        return CaptureResult(frame=frame, region=area, timestamp=time.time())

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
    ) -> Match | None:
        image = self.load_template(template_name)
        offset_x = offset_y = 0
        search = frame
        if region is not None and region.width > 0 and region.height > 0:
            x1 = max(0, region.left)
            y1 = max(0, region.top)
            x2 = min(frame.shape[1], region.right)
            y2 = min(frame.shape[0], region.bottom)
            if x2 <= x1 or y2 <= y1:
                return None
            search = frame[y1:y2, x1:x2]
            offset_x, offset_y = x1, y1

        if search.shape[0] < 3 or search.shape[1] < 3:
            return None
        gray_search = cv2.cvtColor(search, cv2.COLOR_BGR2GRAY) if grayscale else search
        gray_template = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if grayscale else image

        best: Match | None = None
        for scale in scales:
            if scale <= 0:
                continue
            tw = max(1, int(round(gray_template.shape[1] * scale)))
            th = max(1, int(round(gray_template.shape[0] * scale)))
            if tw >= gray_search.shape[1] or th >= gray_search.shape[0]:
                continue
            if scale == 1.0:
                sample = gray_template
            else:
                sample = cv2.resize(gray_template, (tw, th), interpolation=cv2.INTER_AREA)
            result = cv2.matchTemplate(gray_search, sample, cv2.TM_CCOEFF_NORMED)
            _min_val, max_val, _min_loc, max_loc = cv2.minMaxLoc(result)
            if best is None or max_val > best.score:
                best = Match(
                    x=offset_x + int(max_loc[0]),
                    y=offset_y + int(max_loc[1]),
                    width=tw,
                    height=th,
                    score=float(max_val),
                    scale=float(scale),
                )
        if best is not None and best.score >= threshold:
            return best
        if best is not None and best.score >= 0.0:
            # 返回最佳候选（低于阈值），便于 UI 展示“差一点”的分数
            best.score = float(best.score)
        return None

    def best_score(
        self,
        frame: "np.ndarray",
        template_name: str,
        grayscale: bool = True,
        scales: Iterable[float] = (1.0,),
    ) -> float:
        image = self.load_template(template_name)
        gray_search = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if grayscale else frame
        gray_template = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if grayscale else image
        best = 0.0
        for scale in scales:
            tw = max(1, int(round(gray_template.shape[1] * scale)))
            th = max(1, int(round(gray_template.shape[0] * scale)))
            if tw >= gray_search.shape[1] or th >= gray_search.shape[0]:
                continue
            sample = cv2.resize(gray_template, (tw, th), interpolation=cv2.INTER_AREA) if scale != 1.0 else gray_template
            result = cv2.matchTemplate(gray_search, sample, cv2.TM_CCOEFF_NORMED)
            _min, max_val, _min_loc, _max_loc = cv2.minMaxLoc(result)
            best = max(best, float(max_val))
        return best

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()


def draw_matches(
    frame: "np.ndarray",
    matches: list[tuple[Match, str]],
    max_width: int = 720,
) -> "np.ndarray":
    if cv2 is None or np is None:
        raise VisionError("缺少 OpenCV")
    canvas = frame.copy()
    for match, _label in matches:
        color = (80, 220, 120) if match.score >= 0.86 else (60, 180, 255)
        cv2.rectangle(canvas, (match.x, match.y), (match.right, match.bottom), color, 2)
        # OpenCV 的 Hershey 字体不支持中文，预览标签固定用 ASCII，模板名在界面下方展示
        text = f"MATCH {match.score:.2f}"
        (tw, th), baseline = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
        top = max(0, match.y - th - baseline - 4)
        cv2.rectangle(canvas, (match.x, top), (match.x + tw + 8, top + th + baseline + 4), color, -1)
        cv2.putText(
            canvas,
            text,
            (match.x + 4, top + th + 1),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (15, 20, 25),
            1,
            cv2.LINE_AA,
        )
    h, w = canvas.shape[:2]
    if w > max_width:
        ratio = max_width / w
        canvas = cv2.resize(canvas, (max_width, int(h * ratio)), interpolation=cv2.INTER_AREA)
    return canvas


def frame_to_rgb(frame: "np.ndarray") -> "np.ndarray":
    if cv2 is None:
        raise VisionError("缺少 OpenCV")
    return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)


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


def save_rgb_image(rgb: "np.ndarray", path: Path) -> Path:
    if cv2 is None:
        raise VisionError("缺少 OpenCV")
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    return save_frame(bgr, path)
