"""P1 场景/计划测试：只做加载、校验、dry-run、快照。"""

from __future__ import annotations

import shutil
import unittest
import uuid
from contextlib import contextmanager
from pathlib import Path

import yaml

from delta_ops.scenario import (
    RunContext,
    build_snapshot,
    dry_run_plan,
    load_bundle,
    validate_bundle,
)

ROOT = Path(__file__).resolve().parents[1]
TEST_TMP = Path(__file__).resolve().parent / "_tmp"


@contextmanager
def test_dir():
    """在项目内创建临时目录，避开受限环境的系统临时目录。"""
    TEST_TMP.mkdir(parents=True, exist_ok=True)
    path = TEST_TMP / uuid.uuid4().hex
    path.mkdir()
    try:
        yield str(path)
    finally:
        shutil.rmtree(path, ignore_errors=True)


def write_yaml(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )


def script_data(
    script_id: str = "demo",
    steps: list[dict] | None = None,
    version: int = 1,
) -> dict:
    return {
        "id": script_id,
        "name": "演示脚本",
        "version": version,
        "steps": steps
        or [
            {
                "id": "wait_one",
                "action": "wait",
                "label": "等待一秒",
                "with": {"seconds": 1},
            }
        ],
    }


def plan_data(
    plan_id: str = "demo_plan",
    nodes: list[dict] | None = None,
    version: int = 1,
) -> dict:
    return {
        "id": plan_id,
        "name": "演示计划",
        "version": version,
        "concurrency": 1,
        "snapshot": True,
        "nodes": nodes
        or [
            {
                "type": "group",
                "id": "group_one",
                "nodes": [{"type": "script", "ref": "demo"}],
            }
        ],
    }


def make_bundle(temp: str, scripts: dict[str, dict], plans: dict[str, dict]):
    root = Path(temp)
    for name, data in scripts.items():
        write_yaml(root / "scripts" / f"{name}.yaml", data)
    for name, data in plans.items():
        write_yaml(root / "plans" / f"{name}.yaml", data)
    (root / "presets").mkdir(parents=True, exist_ok=True)
    return load_bundle(root)


class ScenarioValidationTests(unittest.TestCase):
    def test_real_examples_load_and_validate(self) -> None:
        bundle = load_bundle(ROOT / "scenarios")
        report = validate_bundle(bundle, ROOT / "assets" / "templates")
        self.assertEqual(len(report.errors), 0, report.format_text())
        self.assertGreaterEqual(len(bundle.scripts), 4)
        self.assertGreaterEqual(len(bundle.plans), 2)
        self.assertGreater(len(report.warnings), 0)  # 模板尚未采集

    def test_duplicate_script_id(self) -> None:
        with test_dir() as temp:
            bundle = make_bundle(
                temp,
                {
                    "one": script_data("demo"),
                    "two": script_data("demo"),
                },
                {},
            )
            report = validate_bundle(bundle)
            self.assertTrue(any(issue.code == "SCRIPT_ID_DUPLICATE" for issue in report.errors))

    def test_unknown_or_password_action_rejected(self) -> None:
        with test_dir() as temp:
            bundle = make_bundle(
                temp,
                {
                    "bad": script_data(
                        "bad",
                        [{"id": "secret", "action": "type_secret", "with": {}}],
                    )
                },
                {},
            )
            report = validate_bundle(bundle)
            self.assertTrue(any(issue.code == "ACTION_FORBIDDEN" for issue in report.errors))

    def test_duplicate_step_id(self) -> None:
        with test_dir() as temp:
            steps = [
                {"id": "same", "action": "wait", "with": {"seconds": 1}},
                {"id": "same", "action": "wait", "with": {"seconds": 1}},
            ]
            bundle = make_bundle(temp, {"bad": script_data("bad", steps)}, {})
            report = validate_bundle(bundle)
            self.assertTrue(any(issue.code == "STEP_ID_DUPLICATE" for issue in report.errors))

    def test_missing_plan_reference(self) -> None:
        with test_dir() as temp:
            bundle = make_bundle(
                temp,
                {"demo": script_data()},
                {"bad_plan": plan_data(nodes=[{"type": "script", "ref": "missing"}])},
            )
            report = validate_bundle(bundle)
            self.assertTrue(any(issue.code == "SCRIPT_REF_MISSING" for issue in report.errors))

    def test_plan_reference_cycle(self) -> None:
        with test_dir() as temp:
            plans = {
                "a": plan_data("a", [{"type": "plan", "ref": "b"}]),
                "b": plan_data("b", [{"type": "plan", "ref": "a"}]),
            }
            bundle = make_bundle(temp, {"demo": script_data()}, plans)
            report = validate_bundle(bundle)
            self.assertTrue(any(issue.code == "PLAN_REF_CYCLE" for issue in report.errors))

    def test_secret_field_rejected(self) -> None:
        with test_dir() as temp:
            steps = [
                {
                    "id": "bad",
                    "action": "type_text",
                    "with": {"target": "qq.png", "text": "x", "password": "should-not-be-here"},
                }
            ]
            bundle = make_bundle(temp, {"bad": script_data("bad", steps)}, {})
            report = validate_bundle(bundle)
            self.assertTrue(any(issue.code.startswith("SECRET") for issue in report.errors))

    def test_missing_template_is_warning_not_error(self) -> None:
        with test_dir() as temp:
            steps = [
                {
                    "id": "click",
                    "action": "click_image",
                    "with": {"template": "missing.png", "timeout": 1},
                }
            ]
            root = Path(temp)
            bundle = make_bundle(temp, {"demo": script_data(steps=steps)}, {})
            report = validate_bundle(bundle, root / "templates")
            self.assertEqual(len(report.errors), 0, report.format_text())
            self.assertTrue(any(issue.code == "TEMPLATE_MISSING" for issue in report.warnings))


class DryRunTests(unittest.TestCase):
    def test_dry_run_order(self) -> None:
        with test_dir() as temp:
            bundle = make_bundle(temp, {"demo": script_data()}, {"demo_plan": plan_data()})
            context = RunContext(account={"label": "账号 01", "qq": "demo01"}, accounts=[])
            result = dry_run_plan("demo_plan", bundle, context)
            self.assertTrue(result.ok, result.format_text())
            kinds = [event.kind for event in result.events]
            self.assertEqual(kinds, ["plan", "group", "script", "step"])

    def test_dry_run_for_each_two_accounts(self) -> None:
        with test_dir() as temp:
            plan = plan_data(
                nodes=[
                    {
                        "type": "for_each",
                        "id": "each",
                        "over": "${accounts.enabled}",
                        "as": "account",
                        "nodes": [{"type": "script", "ref": "demo"}],
                    }
                ]
            )
            bundle = make_bundle(temp, {"demo": script_data()}, {"demo_plan": plan})
            accounts = [
                {"label": "账号 01", "qq": "demo01", "enabled": True},
                {"label": "账号 02", "qq": "demo02", "enabled": True},
            ]
            context = RunContext(account=accounts[0], accounts=accounts)
            result = dry_run_plan("demo_plan", bundle, context)
            self.assertTrue(result.ok, result.format_text())
            self.assertEqual(
                sum(1 for event in result.events if event.kind == "script"),
                2,
            )
            self.assertEqual(
                sum(1 for event in result.events if event.kind == "step"),
                2,
            )

    def test_snapshot_masks_qq(self) -> None:
        with test_dir() as temp:
            bundle = make_bundle(temp, {"demo": script_data()}, {"demo_plan": plan_data()})
            context = RunContext(
                account={"label": "账号 01", "qq": "123456789"},
                accounts=[{"label": "账号 01", "qq": "123456789"}],
            )
            snapshot = build_snapshot(bundle.plans["demo_plan"], bundle, context)
            self.assertNotIn("123456789", snapshot.context["account"]["qq"])
            self.assertNotIn("123456789", snapshot.context["accounts"][0]["qq"])

    def test_snapshot_is_frozen(self) -> None:
        with test_dir() as temp:
            bundle = make_bundle(temp, {"demo": script_data()}, {"demo_plan": plan_data()})
            context = RunContext(account={"label": "账号 01", "qq": "demo01"})
            snapshot = build_snapshot(bundle.plans["demo_plan"], bundle, context)
            self.assertEqual(snapshot.script_versions["demo"], 1)

            bundle.scripts["demo"].version = 99
            self.assertEqual(snapshot.script_versions["demo"], 1)
            new_snapshot = build_snapshot(bundle.plans["demo_plan"], bundle, context)
            self.assertEqual(new_snapshot.script_versions["demo"], 99)
            self.assertNotEqual(snapshot.script_digests["demo"], new_snapshot.script_digests["demo"])


if __name__ == "__main__":
    unittest.main()
