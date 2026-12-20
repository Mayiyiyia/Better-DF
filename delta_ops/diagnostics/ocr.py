"""只读 OCR 适配层。

优先使用 RapidOCR；未安装时诊断仍可运行，只是 OCR 部分标记为不可用。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class OcrBlock:
    text: str
    score: float = 0.0
    box: list[list[float]] = field(default_factory=list)

    @property
    def top(self) -> float:
        return min((point[1] for point in self.box), default=0.0)

    @property
    def left(self) -> float:
        return min((point[0] for point in self.box), default=0.0)

    def to_dict(self) -> dict[str, Any]:
        return {"text": self.text, "score": round(self.score, 4), "box": self.box}


class OcrEngine:
    name = "none"
    available = False

    def __init__(self) -> None:
        self.error = ""

    def read(self, frame: Any) -> list[OcrBlock]:
        return []


class RapidOcrEngine(OcrEngine):
    """兼容 rapidocr / rapidocr_onnxruntime 两种包名。"""

    name = "rapidocr"

    def __init__(self) -> None:
        super().__init__()
        module = None
        try:
            from rapidocr import RapidOCR  # type: ignore

            module = "rapidocr"
        except Exception:
            try:
                from rapidocr_onnxruntime import RapidOCR  # type: ignore

                module = "rapidocr_onnxruntime"
            except Exception as exc:
                self.error = (
                    "未安装 RapidOCR。请运行："
                    "python -m pip install -r requirements-ocr.txt"
                )
                self._detail = str(exc)
                return
        try:
            # 限制 onnxruntime 线程数，避免 OCR 占满所有 CPU 核心；UI 文本都是水平的，关闭角度分类。
            self._engine = RapidOCR(
                params={
                    "EngineConfig.onnxruntime.intra_op_num_threads": 2,
                    "EngineConfig.onnxruntime.inter_op_num_threads": 1,
                    "Global.use_cls": False,
                }
            )
        except Exception:
            try:
                self._engine = RapidOCR()
            except Exception as exc:
                self.error = f"RapidOCR 初始化失败: {exc}"
                return
        self.name = module
        self.available = True
        self._last_key = None
        self._last_blocks: list[OcrBlock] = []

    def _parse_output(self, output: Any) -> list[OcrBlock]:
        # rapidocr 新版本可能返回对象，旧版本返回 (result, elapse)。
        if isinstance(output, tuple):
            output = output[0]
        if output is None:
            return []

        # 新版本对象：boxes / txts / scores
        if hasattr(output, "txts"):
            raw_texts = getattr(output, "txts", None)
            raw_scores = getattr(output, "scores", None)
            raw_boxes = getattr(output, "boxes", None)
            texts = list(raw_texts) if raw_texts is not None else []
            scores = list(raw_scores) if raw_scores is not None else []
            boxes = list(raw_boxes) if raw_boxes is not None else []
            blocks: list[OcrBlock] = []
            for index, text in enumerate(texts):
                box = boxes[index] if index < len(boxes) else []
                score = scores[index] if index < len(scores) else 0.0
                blocks.append(
                    OcrBlock(
                        text=str(text),
                        score=float(score) if score is not None else 0.0,
                        box=self._box_to_list(box),
                    )
                )
            return blocks

        if not isinstance(output, (list, tuple)):
            return []

        blocks = []
        for item in output:
            if not isinstance(item, (list, tuple)) or len(item) < 2:
                continue
            box = self._box_to_list(item[0])
            text = str(item[1])
            score = 0.0
            if len(item) > 2:
                try:
                    score = float(item[2])
                except (TypeError, ValueError):
                    score = 0.0
            blocks.append(OcrBlock(text=text, score=score, box=box))
        return blocks

    @staticmethod
    def _box_to_list(box: Any) -> list[list[float]]:
        result: list[list[float]] = []
        try:
            for point in box:
                result.append([float(point[0]), float(point[1])])
        except Exception:
            return []
        return result

    @staticmethod
    def _frame_key(frame: Any):
        """粗粒度画面指纹：同一画面重复读取时直接复用 OCR，降低 CPU。"""
        try:
            import numpy as np

            small = np.asarray(frame)[::8, ::8]
            quantized = (small // 16).astype(np.uint8)
            return (quantized.shape, quantized.tobytes())
        except Exception:
            return None

    def read(self, frame: Any) -> list[OcrBlock]:
        if not self.available:
            return []
        key = self._frame_key(frame)
        if key is not None and key == self._last_key:
            return self._last_blocks
        try:
            output = self._engine(frame)
            blocks = self._parse_output(output)
            blocks.sort(key=lambda block: (block.top, block.left))
            if key is not None:
                self._last_key = key
                self._last_blocks = blocks
            return blocks
        except Exception as exc:
            self.error = f"OCR 识别失败: {exc}"
            return []


def create_ocr_engine(enabled: bool = True) -> OcrEngine:
    if not enabled:
        engine = OcrEngine()
        engine.error = "已通过 --no-ocr 关闭"
        return engine
    return RapidOcrEngine()
