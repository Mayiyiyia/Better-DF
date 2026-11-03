#!/usr/bin/env python3
"""离线分析一张截图：OCR + 模板匹配 + 报告，不操作游戏。

用法：
    python scripts/analyze_image.py screenshot.png --out diagnostics/offline
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from delta_ops.diagnostics import analyze_frame, create_ocr_engine, redact_text  # noqa: E402
from delta_ops.diagnostics.runner import _annotate, _read_templates  # noqa: E402
from delta_ops.diagnostics.ocr import OcrBlock  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="离线截图分析（无输入）")
    parser.add_argument("image", help="截图路径")
    parser.add_argument("--out", default="", help="输出目录")
    parser.add_argument("--templates", default=str(ROOT / "assets" / "templates"))
    parser.add_argument("--no-ocr", action="store_true")
    parser.add_argument("--threshold", type=float, default=0.80)
    args = parser.parse_args()

    image_path = Path(args.image)
    frame = cv2.imread(str(image_path))
    if frame is None:
        print(f"无法读取图片: {image_path}", file=sys.stderr)
        return 2

    out = Path(args.out) if args.out else ROOT / "diagnostics" / f"offline_{datetime.now():%Y%m%d_%H%M%S}"
    out.mkdir(parents=True, exist_ok=True)

    stats = analyze_frame(frame)
    engine = create_ocr_engine(not args.no_ocr)
    blocks = engine.read(frame) if engine.available else []
    safe_blocks = [OcrBlock(redact_text(b.text), b.score, b.box) for b in blocks]
    matches, candidates, warnings = _read_templates(frame, Path(args.templates), args.threshold)

    if engine.available:
        cv2.imwrite(str(out / "annotated.png"), _annotate(frame, blocks, matches))
    if safe_blocks:
        (out / "ocr.txt").write_text(
            "\n".join(f"{b.text}\t{b.score:.4f}\t{b.box}" for b in safe_blocks),
            encoding="utf-8",
        )

    report = {
        "schema": 1,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "image": str(image_path),
        "capture": stats.to_dict(),
        "ocr": {
            "available": bool(engine.available),
            "engine": engine.name,
            "error": engine.error,
            "redacted": True,
            "blocks": [b.to_dict() for b in safe_blocks],
        },
        "templates": {
            "directory": str(Path(args.templates)),
            "threshold": args.threshold,
            "matches": matches,
            "candidates": candidates,
        },
        "warnings": warnings,
    }
    report_path = out / "report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"输出: {out}")
    print(f"截图: {stats.width}x{stats.height} mean={stats.mean:.1f} black={stats.black}")
    print(f"OCR: {len(safe_blocks)} blocks; 模板: {len(matches)} matches")
    for warning in warnings:
        print(f"[WARN] {warning}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
