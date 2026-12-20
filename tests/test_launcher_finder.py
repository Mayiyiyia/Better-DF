import tempfile
import unittest
from pathlib import Path

from delta_ops.launcher_finder import (
    find_from_common_dirs,
    find_from_registry,
    find_from_running_process,
    find_from_shortcuts,
    find_launcher,
    is_valid_launcher,
    parse_shortcut_target,
)


class LauncherFinderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.launcher = self.root / "Delta Force" / "delta_force_launcher.exe"
        self.launcher.parent.mkdir(parents=True)
        self.launcher.write_bytes(b"MZ")

    def tearDown(self):
        self.tmp.cleanup()

    def test_valid_only_launcher_name(self):
        self.assertTrue(is_valid_launcher(self.launcher))
        other = self.root / "other.exe"
        other.write_bytes(b"MZ")
        self.assertFalse(is_valid_launcher(other))
        self.assertFalse(is_valid_launcher(""))
        self.assertFalse(is_valid_launcher(self.root / "missing" / "delta_force_launcher.exe"))

    def test_registry_install_location(self):
        entries = [
            {"DisplayName": "别的软件", "InstallLocation": str(self.root)},
            {"DisplayName": "三角洲行动", "InstallLocation": str(self.launcher.parent)},
        ]
        self.assertEqual(find_from_registry(entries), self.launcher)

    def test_registry_display_icon_with_index(self):
        entries = [{"DisplayName": "Delta Force", "DisplayIcon": f'"{self.launcher}",0'}]
        self.assertEqual(find_from_registry(entries), self.launcher)

    def test_running_process(self):
        self.assertEqual(
            find_from_running_process(["C:/nope/other.exe", str(self.launcher)]),
            self.launcher,
        )

    def test_shortcut_parse_and_find(self):
        fake = r"C:\Games\Delta Force\delta_force_launcher.exe"
        self.assertEqual(parse_shortcut_target(("xx" + fake + "\x00").encode("utf-16-le")), fake)
        data = ("xx" + str(self.launcher) + "\x00").encode("utf-16-le")
        desk = self.root / "Desktop"
        desk.mkdir()
        (desk / "三角洲行动.lnk").write_bytes(data)
        (desk / "无关.lnk").write_bytes(b"nothing")
        self.assertEqual(find_from_shortcuts([desk]), self.launcher)

    def test_common_dirs(self):
        self.assertEqual(find_from_common_dirs([self.root / "nope", self.root]), self.launcher)

    def test_find_launcher_keeps_valid_current(self):
        self.assertEqual(find_launcher(str(self.launcher), strategies=[]), self.launcher)

    def test_find_launcher_strategy_order_and_failure_isolation(self):
        def boom():
            raise RuntimeError("x")

        found = find_launcher("", strategies=[boom, lambda: self.launcher])
        self.assertEqual(found, self.launcher)
        self.assertIsNone(find_launcher("C:/gone/delta_force_launcher.exe", strategies=[lambda: None]))


if __name__ == "__main__":
    unittest.main()
