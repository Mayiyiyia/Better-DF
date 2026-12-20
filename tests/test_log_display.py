"""日志页显示层清洗测试：人话化、DEBUG抑制、去重、全部显示。"""

import unittest

from delta_ops.log_display import LogDisplayBuffer, humanize, should_display


class HumanizeTest(unittest.TestCase):
    def test_stage_names(self):
        self.assertEqual(
            humanize("[账号 6805] 阶段完成：enter_stronghold，耗时 0 秒"),
            "[账号 6805] 阶段完成：进入特勤处，耗时不足 1 秒",
        )
        self.assertIn("四部门制造", humanize("阶段开始：craft_cycle"))
        self.assertIn("退出游戏", humanize("阶段开始：logout"))
        self.assertIn("进入游戏", humanize("阶段开始：enter_game"))
        self.assertIn("切换账号登录", humanize("脚本开始：login_switch"))
        self.assertIn("阶段完成：登录", humanize("阶段完成：login，耗时 3 秒"))

    def test_wait_and_printwindow(self):
        self.assertEqual(
            humanize("四部门：技术中心：wait（仍在制造）"),
            "四部门：技术中心：制造中",
        )
        self.assertEqual(
            humanize("截图：已启用 PrintWindow 窗口截图（不会包含游戏内悬浮窗）"),
            "截图方式：窗口截图（不含悬浮窗）",
        )

    def test_automas_markers(self):
        self.assertEqual(
            humanize("[BetterDF] RUN_DONE ok=1 fail=0 total=1 stopped=no"),
            "运行结束：成功 1 个，失败 0 个，共 1 个",
        )
        self.assertIn("已手动停止", humanize(
            "[BetterDF] RUN_DONE ok=0 fail=1 total=1 stopped=yes"))
        self.assertEqual(humanize("[BetterDF] RUN_START account=x count=1"), "运行开始")
        self.assertEqual(humanize("[BetterDF] HEARTBEAT t=1"), "")

    def test_filename_not_mangled(self):
        self.assertIn("login_button.png", humanize("模板判定：login_button.png 命中"))


class BufferTest(unittest.TestCase):
    def test_debug_and_noise_suppressed(self):
        buf = LogDisplayBuffer()
        self.assertFalse(buf.append("20:00:00", "DEBUG", "遮罩自检：收到 1 行"))
        self.assertFalse(buf.append("20:00:00", "DEBUG", "模板得分 0.9"))
        self.assertFalse(buf.append("20:00:00", "INFO", "遮罩自检：收到 1 行"))
        self.assertEqual(len(buf.entries), 0)
        self.assertFalse(should_display("DEBUG", "任意"))

    def test_consecutive_dedup(self):
        buf = LogDisplayBuffer()
        buf.append("20:00:00", "INFO", "截图：已启用 PrintWindow 窗口截图（不会包含游戏内悬浮窗）")
        buf.append("20:00:01", "INFO", "截图：已启用 PrintWindow 窗口截图（不会包含游戏内悬浮窗）")
        buf.append("20:00:02", "INFO", "其他日志")
        buf.append("20:00:03", "INFO", "截图：已启用 PrintWindow 窗口截图（不会包含游戏内悬浮窗）")
        self.assertEqual(len(buf.entries), 3)
        self.assertEqual(buf.entries[0].count, 2)
        self.assertIn("×2", buf.entries[0].display_text)
        self.assertEqual(buf.entries[0].stamp, "20:00:01")

    def test_status_words_humanized(self):
        self.assertEqual(humanize("制药台 状态：completed"), "制药台 状态：已完成")
        self.assertEqual(humanize("四部门：防具台：claim（待领取）"), "四部门：防具台：待领取")
        self.assertEqual(humanize("四部门：技术中心：wait（仍在制造）"), "四部门：技术中心：制造中")
        self.assertIn("状态：空闲", humanize("工作台 状态：idle"))
        self.assertIn("状态为 未知", humanize("防具台 领取后状态为 unknown，跳过"))
        self.assertIn("login_button.png", humanize("模板判定：login_button.png 命中"))

    def test_remaining_seconds_formatted(self):
        self.assertEqual(
            humanize("制药台 已开始制造，剩余 28795 秒"),
            "制药台 已开始制造，剩余 7小时59分55秒",
        )
        self.assertEqual(humanize("剩余 90 秒"), "剩余 1分30秒")
        self.assertEqual(humanize("剩余 45 秒"), "剩余 45秒")
        self.assertIn("（剩余 2小时0分0秒）", humanize("技术中心 状态：crafting（7200s）"))

    def test_all_entries_visible_no_filter(self):
        buf = LogDisplayBuffer()
        buf.append("20:00:00", "INFO", "截图方式说明")
        buf.append("20:00:01", "WARNING", "下一个账号已停用")
        buf.append("20:00:02", "ERROR", "登录失败")
        buf.append("20:00:03", "SUCCESS", "制造完成")
        self.assertEqual(len(buf.visible()), 4)

    def test_level_cn_and_cap(self):
        buf = LogDisplayBuffer(max_entries=2)
        for i in range(3):
            buf.append("20:00:00", "WARNING", f"警告{i}")
        self.assertEqual(len(buf.entries), 2)
        self.assertEqual(buf.entries[0].level_cn, "警告")


if __name__ == "__main__":
    unittest.main()
