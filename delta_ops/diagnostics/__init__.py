"""只读诊断。"""

from .ocr import OcrBlock, OcrEngine, RapidOcrEngine, create_ocr_engine
from .redact import redact_text
from .runner import DiagnosticResult, FrameStats, analyze_frame, run_diagnostic

__all__ = [
    "DiagnosticResult",
    "FrameStats",
    "OcrBlock",
    "OcrEngine",
    "RapidOcrEngine",
    "analyze_frame",
    "create_ocr_engine",
    "redact_text",
    "run_diagnostic",
]
