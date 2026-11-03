"""P2 只读诊断的纯逻辑测试：不截图、不点击。"""

from __future__ import annotations

import shutil
import unittest
import uuid
from contextlib import contextmanager
from pathlib import Path

import cv2
import numpy as np

from delta_ops.diagnostics import (
    RapidOcrEngine,
    analyze_frame,
    create_ocr_engine,
    redact_text,
)
from delta_ops.diagnostics.runner import _read_templates

TEST_TMP = Path(__file__).resolve().parent / "_tmp"


@contextmanager
def test_dir():
    TEST_TMP.mkdir(parents=True, exist_ok=True)
    path = TEST_TMP / uuid.uuid4().hex
    path.mkdir()
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


class FrameTests(unittest.TestCase):
    def test_black_frame_detected(self) -> None:
        stats = analyze_frame(np.zeros((120, 200, 3), dtype=np.uint8))
        self.assertTrue(stats.black)
        self.assertEqual((stats.width, stats.height), (200, 120))

    def test_white_frame_not_black(self) -> None:
        stats = analyze_frame(np.full((120, 200, 3), 255, dtype=np.uint8))
        self.assertFalse(stats.black)
        self.assertGreater(stats.mean, 200)


class PrivacyTests(unittest.TestCase):
    def test_redact_long_numbers(self) -> None:
        text = "QQ 123456789 时间 06:43:18 数量 150"
        masked = redact_text(text)
        self.assertNotIn("123456789", masked)
        self.assertIn("123****789", masked)
        self.assertIn("06:43:18", masked)
        self.assertIn("150", masked)


class OcrTests(unittest.TestCase):
    def test_disabled_ocr_is_reported(self) -> None:
        engine = create_ocr_engine(False)
        self.assertFalse(engine.available)
        self.assertIn("--no-ocr", engine.error)

    def test_parse_rapidocr_output_object(self) -> None:
        class Output:
            boxes = np.array([[[1, 2], [11, 2], [11, 12], [1, 12]]], dtype=float)
            txts = ("测试",)
            scores = (0.91,)

        engine = RapidOcrEngine.__new__(RapidOcrEngine)
        blocks = engine._parse_output(Output())
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0].text, "测试")
        self.assertAlmostEqual(blocks[0].score, 0.91)
        self.assertEqual(blocks[0].box[0], [1.0, 2.0])


class TemplateTests(unittest.TestCase):
    def test_template_match(self) -> None:
        with test_dir() as temp:
            template = np.random.default_rng(7).integers(
                0, 255, size=(24, 24, 3), dtype=np.uint8
            )
            cv2.imwrite(str(temp / "button.png"), template)
            frame = np.zeros((160, 220, 3), dtype=np.uint8)
            frame[60:84, 80:104] = template
            matches, candidates, warnings = _read_templates(frame, temp, threshold=0.8)
            self.assertTrue(matches, warnings)
            self.assertEqual((matches[0]["x"], matches[0]["y"]), (80, 60))
            self.assertGreaterEqual(candidates[0]["score"], 0.8)


if __name__ == "__main__":
    unittest.main()
