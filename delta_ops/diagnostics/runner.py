"""只读诊断：截图、窗口/DPI、OCR、模板匹配、诊断包。

这个模块不发送任何键鼠输入，也不启动/关闭游戏。
"""

from __future__ import annotations

import ctypes
import json
import platform
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from ..constants import ROOT, SUPPORTED_TEMPLATE_EXT, TEMPLATE_DIR, VERSION
from ..vision import (
    Region,
    ScreenCapture,
    TemplateMatcher,
    VisionError,
    save_frame,
)
from ..windows import (
    client_area,
    enable_dpi_awareness,
    find_window,
    is_foreground,
    list_windows,
    virtual_screen_rect,
)
from .ocr import OcrBlock, create_ocr_engine
from .redact import redact_text


@dataclass
class DiagnosticResult:
    ok: bool
    out_dir: Path
    report_path: Path
    report: dict[str, Any]
    zip_path: Path | None = None
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def summary(self) -> str:
        lines = [
            f"诊断目录: {self.out_dir}",
            f"报告: {self.report_path}",
            f"结果: {'OK' if self.ok else 'FAILED'}",
        ]
        if self.zip_path:
            lines.append(f"诊断包: {self.zip_path}")
        for warning in self.warnings:
            lines.append(f"[WARN] {warning}")
        for error in self.errors:
            lines.append(f"[ERROR] {error}")
        return "\n".join(lines)


@dataclass
class FrameStats:
    mean: float
    dark_ratio: float
    black: bool
    width: int
    height: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "mean": round(self.mean, 3),
            "dark_ratio": round(self.dark_ratio, 5),
            "black": self.black,
            "width": self.width,
            "height": self.height,
        }


def analyze_frame(frame: np.ndarray) -> FrameStats:
    if frame is None or frame.size == 0:
        return FrameStats(0.0, 1.0, True, 0, 0)
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    mean = float(gray.mean())
    dark_ratio = float((gray < 8).mean())
    height, width = gray.shape[:2]
    return FrameStats(
        mean=mean,
        dark_ratio=dark_ratio,
        black=mean < 8.0 or dark_ratio > 0.98,
        width=int(width),
        height=int(height),
    )


def _dpi_for_window(hwnd: int) -> int:
    try:
        return int(ctypes.windll.user32.GetDpiForWindow(hwnd))
    except Exception:
        return 96


def _screen_info() -> dict[str, Any]:
    x, y, width, height = virtual_screen_rect()
    return {
        "virtual": {"x": x, "y": y, "width": width, "height": height},
        "primary": {
            "width": int(ctypes.windll.user32.GetSystemMetrics(0)),
            "height": int(ctypes.windll.user32.GetSystemMetrics(1)),
        },
    }


def _template_files(template_dir: Path) -> list[Path]:
    if not template_dir.exists():
        return []
    return sorted(
        path
        for path in template_dir.rglob("*")
        if path.is_file() and path.suffix.lower() in SUPPORTED_TEMPLATE_EXT
    )


def _annotate(
    frame: np.ndarray,
    ocr_blocks: list[OcrBlock],
    matches: list[dict[str, Any]],
) -> np.ndarray:
    canvas = frame.copy()
    for index, block in enumerate(ocr_blocks, start=1):
        if len(block.box) < 2:
            continue
        points = np.array(block.box, dtype=np.int32).reshape((-1, 1, 2))
        cv2.polylines(canvas, [points], True, (80, 220, 120), 2)
        x = int(points[:, 0, 0].min())
        y = int(points[:, 0, 1].min())
        label = f"OCR{index}"
        cv2.putText(
            canvas,
            label,
            (x, max(14, y - 5)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            (40, 180, 100),
            1,
            cv2.LINE_AA,
        )

    for index, item in enumerate(matches, start=1):
        x, y = int(item["x"]), int(item["y"])
        w, h = int(item["width"]), int(item["height"])
        cv2.rectangle(canvas, (x, y), (x + w, y + h), (60, 180, 255), 2)
        cv2.putText(
            canvas,
            f"T{index} {item['score']:.2f}",
            (x, max(14, y - 6)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            (40, 140, 230),
            1,
            cv2.LINE_AA,
        )
    return canvas


def _read_templates(
    frame: np.ndarray,
    template_dir: Path,
    threshold: float = 0.80,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    warnings: list[str] = []
    files = _template_files(template_dir)
    if not template_dir.exists():
        warnings.append(f"模板目录不存在: {template_dir}")
        return [], [], warnings
    if not files:
        warnings.append(f"模板目录为空: {template_dir}")
        return [], [], warnings

    matcher = TemplateMatcher(template_dir)
    matches: list[dict[str, Any]] = []
    candidates: list[dict[str, Any]] = []
    for path in files:
        rel = path.relative_to(template_dir).as_posix()
        try:
            score = matcher.best_score(frame, rel, scales=(1.0,))
        except Exception as exc:
            warnings.append(f"模板读取失败 {rel}: {exc}")
            continue
        item: dict[str, Any] = {"template": rel, "score": round(float(score), 4)}
        candidates.append(item)
        if score >= threshold:
            try:
                match = matcher.match(frame, rel, threshold=threshold, scales=(1.0,))
            except Exception:
                match = None
            if match is not None:
                item.update(
                    {
                        "x": int(match.x),
                        "y": int(match.y),
                        "width": int(match.width),
                        "height": int(match.height),
                        "scale": float(match.scale),
                    }
                )
                matches.append(item)
    candidates.sort(key=lambda entry: entry["score"], reverse=True)
    return matches, candidates[:20], warnings


def _write_report(out_dir: Path, report: dict[str, Any]) -> Path:
    path = out_dir / "report.json"
    path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    return path


def run_diagnostic(
    window_query: str = "三角洲行动",
    out_dir: Path | str | None = None,
    template_dir: Path | str | None = None,
    use_ocr: bool = True,
    zip_output: bool = False,
) -> DiagnosticResult:
    """只读诊断一次；不会发送任何键鼠输入。"""
    enable_dpi_awareness()
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out = Path(out_dir) if out_dir else ROOT / "diagnostics" / timestamp
    out.mkdir(parents=True, exist_ok=True)
    templates = Path(template_dir) if template_dir else TEMPLATE_DIR
    warnings: list[str] = []
    errors: list[str] = []
    report: dict[str, Any] = {
        "schema": 1,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "project_version": VERSION,
        "platform": platform.platform(),
        "query": window_query,
        "screen": _screen_info(),
        "window": None,
        "client_area": None,
        "dpi": None,
        "capture": None,
        "ocr": None,
        "templates": None,
        "warnings": warnings,
        "errors": errors,
        "status": "failed",
    }

    window = find_window(window_query)
    if window is None:
        errors.append(f"未找到窗口: {window_query}")
        report["available_windows"] = [
            item.to_dict() for item in list_windows()[:30]
        ]
        report_path = _write_report(out, report)
        return DiagnosticResult(
            ok=False,
            out_dir=out,
            report_path=report_path,
            report=report,
            errors=errors,
            warnings=warnings,
        )

    report["window"] = window.to_dict()
    exe_lower = window.exe.lower()
    if window.class_name != "UnrealWindow" and not any(
        marker in exe_lower for marker in ("deltaforce", "delta_force", "wegame")
    ):
        warnings.append(
            "选中的窗口不是已知的三角洲游戏/启动器窗口；"
            "请用 --list-windows 确认标题，避免截错窗口"
        )
    report["dpi"] = {
        "dpi": _dpi_for_window(window.hwnd),
        "scale_percent": round(_dpi_for_window(window.hwnd) / 96 * 100, 1),
    }
    area = client_area(window.hwnd)
    if area is None:
        errors.append("窗口客户区无效（可能已最小化或不可见）")
        report_path = _write_report(out, report)
        return DiagnosticResult(
            ok=False,
            out_dir=out,
            report_path=report_path,
            report=report,
            errors=errors,
            warnings=warnings,
        )

    report["client_area"] = {
        "x": area.x,
        "y": area.y,
        "width": area.width,
        "height": area.height,
    }
    if not is_foreground(window.hwnd):
        warnings.append("目标窗口当前不在前台；诊断截图可能被其他窗口遮挡（程序不会自动抢焦点）")

    capture = ScreenCapture()
    try:
        result = capture.capture(Region(area.x, area.y, area.width, area.height))
    except VisionError as exc:
        errors.append(f"截图失败: {exc}")
        report_path = _write_report(out, report)
        return DiagnosticResult(
            ok=False,
            out_dir=out,
            report_path=report_path,
            report=report,
            errors=errors,
            warnings=warnings,
        )
    finally:
        capture.close()

    frame = result.frame
    stats = analyze_frame(frame)
    report["capture"] = {
        **stats.to_dict(),
        "backend": capture.backend,
        "file": "capture.png",
    }
    if stats.black:
        warnings.append("截图接近全黑；请确认不是全屏独占/HDR/窗口被遮挡")
    save_frame(frame, out / "capture.png")

    ocr_engine = create_ocr_engine(use_ocr)
    ocr_blocks: list[OcrBlock] = []
    if ocr_engine.available:
        ocr_blocks = ocr_engine.read(frame)
    else:
        warnings.append(ocr_engine.error or "OCR 不可用")
    safe_blocks = [
        OcrBlock(text=redact_text(block.text), score=block.score, box=block.box)
        for block in ocr_blocks
    ]
    report["ocr"] = {
        "available": bool(ocr_engine.available),
        "engine": ocr_engine.name,
        "error": ocr_engine.error,
        "redacted": True,
        "blocks": [block.to_dict() for block in safe_blocks],
        "text": "\n".join(block.text for block in safe_blocks),
    }
    if safe_blocks:
        (out / "ocr.txt").write_text(
            "\n".join(
                f"{block.text}\t{block.score:.4f}\t{block.box}" for block in safe_blocks
            ),
            encoding="utf-8",
        )
    warnings.append("OCR 文本已对长数字脱敏；原始截图仍需人工检查后再外发")

    matches, candidates, template_warnings = _read_templates(frame, templates)
    warnings.extend(template_warnings)
    report["templates"] = {
        "directory": str(templates),
        "count": len(_template_files(templates)),
        "threshold": 0.80,
        "matches": matches,
        "candidates": candidates,
    }

    annotated = _annotate(frame, ocr_blocks, matches)
    save_frame(annotated, out / "annotated.png")
    report["annotated_file"] = "annotated.png"
    report["status"] = "ok" if not errors else "failed"
    report_path = _write_report(out, report)

    zip_path = None
    if zip_output:
        try:
            archive = shutil.make_archive(str(out), "zip", root_dir=out)
            zip_path = Path(archive)
        except Exception as exc:
            warnings.append(f"诊断包压缩失败: {exc}")

    return DiagnosticResult(
        ok=not errors,
        out_dir=out,
        report_path=report_path,
        report=report,
        zip_path=zip_path,
        errors=errors,
        warnings=warnings,
    )
