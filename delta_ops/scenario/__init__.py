"""场景/计划引擎（数据、校验、dry-run）。

键鼠执行由 `scenario.executor.ScriptExecutor` 负责；组合计划目前只用于演练/校验。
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
