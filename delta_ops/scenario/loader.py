"""YAML 场景/计划加载器。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .models import (
    AtomicScript,
    Plan,
    ScenarioBundle,
    ValidationIssue,
    _as_dict,
)

try:  # PyYAML 是 Phase 1 运行依赖；测试环境可能通过 PYTHONPATH 提供。
    import yaml  # type: ignore
except ImportError:  # pragma: no cover - 真实运行会安装依赖
    yaml = None


class ScenarioDependencyError(RuntimeError):
    """缺少 YAML 依赖。"""


def _require_yaml() -> None:
    if yaml is None:
        raise ScenarioDependencyError(
            "缺少 PyYAML。请先运行：python -m pip install -r requirements.txt"
        )


def load_yaml_file(path: Path) -> Any:
    """读取单个 YAML 文件；解析错误抛出 ValueError（带文件名）。"""
    _require_yaml()
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path}: 不是 UTF-8 文件: {exc}") from exc
    try:
        return yaml.safe_load(text)
    except Exception as exc:  # yaml.YAMLError 需要 yaml 存在
        raise ValueError(f"{path}: YAML 解析失败: {exc}") from exc


def _iter_yaml(root: Path) -> list[Path]:
    if not root.exists():
        return []
    return sorted(
        path
        for path in root.rglob("*")
        if path.is_file() and path.suffix.lower() in {".yaml", ".yml"}
    )


def _rel(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return str(path)


def load_bundle(root: Path | str) -> ScenarioBundle:
    """加载 `scenarios/` 目录下的 scripts/plans/presets。

    解析错误、重复 id 会记录到 bundle.issues；
    字段级校验由 validation.validate_bundle 完成。
    """
    root = Path(root)
    bundle = ScenarioBundle(root=root)
    if not root.exists():
        bundle.issues.append(
            ValidationIssue("error", "SCENARIOS_ROOT_MISSING", f"目录不存在: {root}", str(root))
        )
        return bundle

    scripts_dir = root / "scripts"
    plans_dir = root / "plans"
    presets_dir = root / "presets"

    for path in _iter_yaml(scripts_dir):
        rel = _rel(path, root)
        try:
            raw = load_yaml_file(path)
        except Exception as exc:
            bundle.issues.append(ValidationIssue("error", "YAML_PARSE", str(exc), rel))
            continue
        if not isinstance(raw, dict):
            bundle.issues.append(
                ValidationIssue("error", "SCRIPT_NOT_MAPPING", "脚本根节点必须是对象", rel)
            )
            continue
        script = AtomicScript.from_dict(raw, source_path=rel)
        if not script.id:
            bundle.issues.append(
                ValidationIssue("error", "SCRIPT_ID_MISSING", "脚本缺少 id", rel)
            )
            continue
        if script.id in bundle.scripts:
            bundle.issues.append(
                ValidationIssue(
                    "error",
                    "SCRIPT_ID_DUPLICATE",
                    f"脚本 id 重复: {script.id}",
                    rel,
                )
            )
            continue
        bundle.scripts[script.id] = script

    for path in _iter_yaml(plans_dir):
        rel = _rel(path, root)
        try:
            raw = load_yaml_file(path)
        except Exception as exc:
            bundle.issues.append(ValidationIssue("error", "YAML_PARSE", str(exc), rel))
            continue
        if not isinstance(raw, dict):
            bundle.issues.append(
                ValidationIssue("error", "PLAN_NOT_MAPPING", "计划根节点必须是对象", rel)
            )
            continue
        plan = Plan.from_dict(raw, source_path=rel)
        if not plan.id:
            bundle.issues.append(
                ValidationIssue("error", "PLAN_ID_MISSING", "计划缺少 id", rel)
            )
            continue
        if plan.id in bundle.plans:
            bundle.issues.append(
                ValidationIssue(
                    "error",
                    "PLAN_ID_DUPLICATE",
                    f"计划 id 重复: {plan.id}",
                    rel,
                )
            )
            continue
        bundle.plans[plan.id] = plan

    for path in _iter_yaml(presets_dir):
        rel = _rel(path, root)
        try:
            raw = load_yaml_file(path)
        except Exception as exc:
            bundle.issues.append(ValidationIssue("error", "YAML_PARSE", str(exc), rel))
            continue
        if not isinstance(raw, dict):
            bundle.issues.append(
                ValidationIssue("error", "PRESET_NOT_MAPPING", "预设根节点必须是对象", rel)
            )
            continue
        preset_id = str(raw.get("id") or "")
        if not preset_id:
            bundle.issues.append(
                ValidationIssue("error", "PRESET_ID_MISSING", "预设缺少 id", rel)
            )
            continue
        if preset_id in bundle.presets:
            bundle.issues.append(
                ValidationIssue(
                    "error",
                    "PRESET_ID_DUPLICATE",
                    f"预设 id 重复: {preset_id}",
                    rel,
                )
            )
            continue
        values = _as_dict(raw.get("values"))
        bundle.presets[preset_id] = values

    if not bundle.scripts:
        bundle.issues.append(
            ValidationIssue("warning", "NO_SCRIPTS", "没有找到任何原子脚本", _rel(scripts_dir, root))
        )
    if not bundle.plans:
        bundle.issues.append(
            ValidationIssue("warning", "NO_PLANS", "没有找到任何组合计划", _rel(plans_dir, root))
        )

    return bundle
