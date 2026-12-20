"""2026-12-20 用户流程决定回归测试。

QQ 校验移鼠标+重试2次跳号、密码回填5秒、验证码关启动器跳号、
游戏更新结束整轮、一键补齐/生产模板得分与交叉不误命中。
"""

from __future__ import annotations

import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


class FlowDecisionSourceTests(unittest.TestCase):
    def test_qq_verify_moves_mouse_and_retries_twice_no_ime_rotation(self) -> None:
        src = _read("delta_ops/scenario/executor.py")
        self.assertIn("_move_mouse_away", src)
        self.assertIn("max_attempts = 2 if verify else 1", src)
        self.assertNotIn("type_text_vk", src)
        self.assertNotIn("post_text_message", src)
        self.assertIn("QQ 校验失败（已重试 2 次）", src)

    def test_password_wait_5s_message(self) -> None:
        src = _read("delta_ops/scenario/executor.py")
        self.assertIn("密码没有回填成功", src)
        self.assertNotIn("请先在启动器保存", src)
        for name in ("login.yaml", "login_switch.yaml"):
            yaml = _read(f"scenarios/scripts/official_launcher/{name}")
            self.assertIn("timeout: 5", yaml)

    def test_captcha_skips_account_and_closes_launcher(self) -> None:
        runner = _read("delta_ops/runner.py")
        self.assertIn("flow.close_launcher()", runner)
        self.assertIn("关闭启动器，继续下一个账号", runner)
        self.assertNotIn("检测到验证码，任务已停止", runner)

    def test_game_update_ends_whole_run_without_clicking(self) -> None:
        machine = _read("delta_ops/state_machine.py")
        self.assertIn("class GameUpdateRequired", machine)
        self.assertIn("_update_visible", machine)
        self.assertNotIn("_click_update_text", machine)
        runner = _read("delta_ops/runner.py")
        self.assertIn("游戏需要更新，任务结束", runner)


def _best_score(frame_gray, template_gray):
    """灰度 TM_CCOEFF_NORMED 最佳得分（numpy FFT 实现，与 cv2 同定义）。"""
    import numpy as np

    f = frame_gray.astype(np.float64)
    t = template_gray.astype(np.float64)
    th, tw = t.shape
    fh, fw = f.shape
    t_mean = t.mean()
    t_centered = t - t_mean
    t_norm = np.sqrt((t_centered**2).sum())
    # 互相关（FFT）
    shape = (fh + th, fw + tw)
    corr = np.fft.irfft2(
        np.fft.rfft2(f, shape) * np.fft.rfft2(t_centered[::-1, ::-1], shape), shape
    )[th - 1 : fh, tw - 1 : fw]
    # 局部和与平方和（积分图）
    def integral(a):
        return np.pad(a, ((1, 0), (1, 0))).cumsum(0).cumsum(1)

    s1 = integral(f)
    s2 = integral(f * f)
    n = th * tw
    win_sum = s1[th:, tw:] - s1[:-th, tw:] - s1[th:, :-tw] + s1[:-th, :-tw]
    win_sq = s2[th:, tw:] - s2[:-th, tw:] - s2[th:, :-tw] + s2[:-th, :-tw]
    var = np.maximum(win_sq - win_sum**2 / n, 0.0)
    denom = np.sqrt(var) * t_norm
    with np.errstate(divide="ignore", invalid="ignore"):
        scores = np.where(denom > 0, corr / np.maximum(denom, 1e-9), 0.0)
    return float(scores.max())


class CraftTemplateTests(unittest.TestCase):
    def test_supply_produce_templates_match_and_cross_reject(self) -> None:
        try:
            import numpy as np
            from PIL import Image
        except ImportError:
            self.skipTest("numpy/PIL 不可用")
        shots = ROOT.parents[3] / "user" / "media_library" / "image"
        if not (shots / "42.png").exists():
            self.skipTest("用户截图不在本机（真机环境跳过）")

        def gray(path):
            img = np.asarray(Image.open(path).convert("RGB")).astype(np.float64)
            return img @ np.array([0.114, 0.587, 0.299])

        def roi(path):  # 注册表 ROI (0.50,0.66,0.50,0.34) @1920x1080
            return gray(path)[712:1079, 960:1920]

        supply = gray(ROOT / "assets/templates/craft/supply.png")
        produce = gray(ROOT / "assets/templates/craft/produce.png")
        self.assertGreaterEqual(_best_score(roi(shots / "42.png"), supply), 0.99)
        self.assertGreaterEqual(_best_score(roi(shots / "44.png"), produce), 0.99)
        self.assertLess(_best_score(roi(shots / "44.png"), supply), 0.78)
        self.assertLess(_best_score(roi(shots / "42.png"), produce), 0.78)


if __name__ == "__main__":
    unittest.main()
