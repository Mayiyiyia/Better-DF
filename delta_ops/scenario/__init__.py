"""P1 场景/计划引擎（数据、校验、dry-run）。

不包含键鼠执行；真正的输入在后续阶段接入。
"""

from .dryrun import DryRunEvent, DryRunResult, build_snapshot, dry_run_plan
from .loader import ScenarioDependencyError, load_bundle, load_yaml_file
from .models import (
    ALLOWED_ACTIONS,
    ALLOWED_NODE_TYPES,
    AtomicScript,
    Plan,
    PlanNode,
    RunContext,
    RunSnapshot,
    ScenarioBundle,
    ScriptStep,
    ValidationIssue,
    ValidationReport,
)
from .validation import validate_bundle

__all__ = [
    "ALLOWED_ACTIONS",
    "ALLOWED_NODE_TYPES",
    "AtomicScript",
    "DryRunEvent",
    "DryRunResult",
    "Plan",
    "PlanNode",
    "RunContext",
    "RunSnapshot",
    "ScenarioBundle",
    "ScenarioDependencyError",
    "ScriptStep",
    "ValidationIssue",
    "ValidationReport",
    "build_snapshot",
    "dry_run_plan",
    "load_bundle",
    "load_yaml_file",
    "validate_bundle",
]
