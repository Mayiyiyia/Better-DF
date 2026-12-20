"""场景/计划静态校验：不执行、不发送输入。"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

from .models import (
    ALLOWED_ACTIONS,
    ALLOWED_NODE_TYPES,
    ALLOWED_ON_ERROR,
    SCRIPT_ID_RE,
    SECRET_KEYS,
    AtomicScript,
    Plan,
    PlanNode,
    ScenarioBundle,
    ScriptStep,
    ValidationIssue,
    ValidationReport,
    _as_dict,
    _as_int,
)

REQUIRED_PARAMS: dict[str, tuple[str, ...]] = {
    "launch": ("path",),
    "close_process": ("name",),
    "wait": ("seconds",),
    "click_image": ("template",),
    "wait_image": ("template",),
    "type_text": ("text",),
    "wait_password_filled": (),
    "press": ("keys",),
    "ocr_read": ("region", "variable"),
    "ocr_assert": ("region",),
    "ocr_click": ("text",),
    "wait_text": ("text",),
    "screenshot": ("name",),
    "log": ("message",),
    "wait_for_user": ("message",),
    "set": ("name", "value"),
}

IMAGE_ACTIONS = frozenset({"click_image", "wait_image"})
FORBIDDEN_ACTIONS = frozenset({"type_secret"})
SECRET_STRING_MARKERS = ("account.password", "type_secret")


def _issue(
    report: ValidationReport,
    level: str,
    code: str,
    message: str,
    path: str = "",
    node_id: str = "",
) -> None:
    report.issues.append(ValidationIssue(level, code, message, path, node_id))


def _scan_secret(value: Any, report: ValidationReport, path: str, node_id: str = "") -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            key_text = str(key)
            if key_text.lower() in SECRET_KEYS:
                _issue(
                    report,
                    "error",
                    "SECRET_FIELD",
                    f"脚本/计划中不允许出现密码字段: {key_text}",
                    path,
                    node_id,
                )
            _scan_secret(item, report, path, node_id)
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            _scan_secret(item, report, path, node_id)
        return
    if isinstance(value, str):
        for marker in SECRET_STRING_MARKERS:
            if marker in value:
                _issue(
                    report,
                    "error",
                    "SECRET_REFERENCE",
                    f"不允许引用密码/密码动作: {marker}",
                    path,
                    node_id,
                )


def _check_template(
    report: ValidationReport,
    template: Any,
    path: str,
    node_id: str,
    templates_dir: Path | None,
) -> None:
    if not isinstance(template, str) or not template.strip():
        _issue(report, "error", "TEMPLATE_EMPTY", "模板路径为空", path, node_id)
        return
    if "${" in template:
        return
    if templates_dir is None:
        return
    target = templates_dir / template
    if not target.exists():
        _issue(
            report,
            "warning",
            "TEMPLATE_MISSING",
            f"模板尚未采集（允许）: {template}",
            path,
            node_id,
        )


def _check_timeout(value: Any, report: ValidationReport, path: str, node_id: str) -> None:
    if value is None:
        return
    if isinstance(value, (int, float)):
        if value <= 0:
            _issue(report, "error", "TIMEOUT_INVALID", f"超时必须 > 0: {value}", path, node_id)
        return
    if isinstance(value, str):
        if not value.strip():
            _issue(report, "error", "TIMEOUT_EMPTY", "超时为空", path, node_id)
        return
    _issue(report, "warning", "TIMEOUT_TYPE", f"超时类型可疑: {type(value).__name__}", path, node_id)


def _validate_step(
    report: ValidationReport,
    script: AtomicScript,
    step: ScriptStep,
    templates_dir: Path | None,
) -> None:
    path = script.source_path
    node_id = step.id or "<step>"
    if not step.id:
        _issue(report, "error", "STEP_ID_MISSING", "步骤缺少 id", path, node_id)
    if not step.action:
        _issue(report, "error", "STEP_ACTION_MISSING", "步骤缺少 action", path, node_id)
        return

    if step.action in FORBIDDEN_ACTIONS:
        _issue(
            report,
            "error",
            "ACTION_FORBIDDEN",
            "方案 B 禁止密码动作 type_secret；程序只输入 QQ",
            path,
            node_id,
        )
        return
    if step.action not in ALLOWED_ACTIONS:
        _issue(report, "error", "ACTION_UNKNOWN", f"未知动作: {step.action}", path, node_id)
        return

    params = _as_dict(step.params)
    for key, value in params.items():
        if str(key).lower() in SECRET_KEYS:
            _issue(report, "error", "SECRET_PARAM", f"步骤参数不允许: {key}", path, node_id)

    for key in REQUIRED_PARAMS.get(step.action, ()):
        if key not in params or params.get(key) in ("", None):
            _issue(
                report,
                "error",
                "PARAM_MISSING",
                f"动作 {step.action} 缺少参数: {key}",
                path,
                node_id,
            )

    if step.action in IMAGE_ACTIONS:
        _check_template(report, params.get("template"), path, node_id, templates_dir)
    if step.action == "type_text" and not params.get("target") and not params.get("region") and not params.get("detect"):
        _issue(report, "error", "PARAM_MISSING", "type_text 需要 target、region 或 detect", path, node_id)
    if step.action == "wait_password_filled":
        if not params.get("target") and not params.get("region") and not params.get("detect"):
            _issue(
                report,
                "error",
                "PARAM_MISSING",
                "wait_password_filled 需要 target、region 或 detect",
                path,
                node_id,
            )
        if params.get("target"):
            _check_template(report, params.get("target"), path, node_id, templates_dir)
        if params.get("timeout") is None and step.timeout is None:
            _issue(
                report,
                "warning",
                "PASSWORD_WAIT_NO_TIMEOUT",
                "等待密码回填建议设置 timeout，避免卡住",
                path,
                node_id,
            )
    if step.action == "ocr_assert":
        if "contains" not in params and "equals" not in params:
            _issue(
                report,
                "error",
                "PARAM_MISSING",
                "ocr_assert 需要 contains 或 equals",
                path,
                node_id,
            )
    if step.action == "click" and not params.get("region"):
        for key in ("x", "y"):
            if key not in params:
                _issue(report, "warning", "PARAM_MISSING", f"click 缺少坐标: {key}", path, node_id)
    if step.action in {"focus_window", "wait_window"} and not params.get("class") and not params.get("title"):
        _issue(
            report,
            "error",
            "PARAM_MISSING",
            f"{step.action} 需要 title 或 class",
            path,
            node_id,
        )

    if step.on_error and step.on_error not in ALLOWED_ON_ERROR:
        _issue(
            report,
            "error",
            "ON_ERROR_INVALID",
            f"on_error 不支持: {step.on_error}",
            path,
            node_id,
        )
    if step.screenshot and step.screenshot not in {"never", "on_error", "always"}:
        _issue(
            report,
            "error",
            "SCREENSHOT_MODE_INVALID",
            f"screenshot 不支持: {step.screenshot}",
            path,
            node_id,
        )
    _check_timeout(step.timeout, report, path, node_id)
    if step.retry:
        retry_max = _as_int(step.retry.get("max"), 0)
        if retry_max < 0:
            _issue(report, "error", "RETRY_INVALID", "retry.max 不能为负", path, node_id)
    _scan_secret(step.params, report, path, node_id)


def _validate_script(
    report: ValidationReport,
    script: AtomicScript,
    templates_dir: Path | None,
) -> None:
    path = script.source_path
    if not SCRIPT_ID_RE.match(script.id):
        _issue(
            report,
            "error",
            "SCRIPT_ID_INVALID",
            f"脚本 id 只能用小写字母/数字/下划线: {script.id}",
            path,
        )
    if not script.name.strip():
        _issue(report, "error", "SCRIPT_NAME_MISSING", "脚本缺少 name", path)
    if script.version <= 0:
        _issue(report, "error", "SCRIPT_VERSION_INVALID", "脚本 version 必须 > 0", path)
    if not script.steps:
        _issue(report, "error", "SCRIPT_STEPS_EMPTY", "脚本没有步骤", path)
        return

    seen: set[str] = set()
    for step in script.steps:
        if step.id:
            if step.id in seen:
                _issue(
                    report,
                    "error",
                    "STEP_ID_DUPLICATE",
                    f"步骤 id 重复: {step.id}",
                    path,
                    step.id,
                )
            seen.add(step.id)
        _validate_step(report, script, step, templates_dir)
    _scan_secret(script.params, report, path)


def _node_label(node: PlanNode, index: int) -> str:
    return node.id or node.ref or f"{node.type or 'node'}[{index}]"


def _iter_nodes(nodes: Iterable[PlanNode]) -> Iterable[PlanNode]:
    for node in nodes:
        yield node
        yield from _iter_nodes(node.nodes)


def _plan_refs(plan: Plan) -> list[str]:
    return [
        node.ref
        for node in _iter_nodes(plan.nodes)
        if node.type == "plan" and node.ref
    ]


def _validate_node(
    report: ValidationReport,
    plan: Plan,
    node: PlanNode,
    bundle: ScenarioBundle,
) -> None:
    path = plan.source_path
    node_id = _node_label(node, 0)
    if node.type not in ALLOWED_NODE_TYPES:
        _issue(
            report,
            "error",
            "NODE_TYPE_UNKNOWN",
            f"未知节点类型: {node.type}",
            path,
            node_id,
        )
        return

    if node.type == "script":
        if not node.ref:
            _issue(report, "error", "NODE_REF_MISSING", "script 节点缺少 ref", path, node_id)
        elif node.ref not in bundle.scripts:
            _issue(
                report,
                "error",
                "SCRIPT_REF_MISSING",
                f"引用的脚本不存在: {node.ref}",
                path,
                node_id,
            )
    elif node.type == "plan":
        if not node.ref:
            _issue(report, "error", "NODE_REF_MISSING", "plan 节点缺少 ref", path, node_id)
        elif node.ref not in bundle.plans:
            _issue(
                report,
                "error",
                "PLAN_REF_MISSING",
                f"引用的计划不存在: {node.ref}",
                path,
                node_id,
            )
    elif node.type in {"group", "for_each"}:
        if not node.nodes:
            _issue(
                report,
                "error",
                "NODE_CHILDREN_EMPTY",
                f"{node.type} 节点没有子节点",
                path,
                node_id,
            )
        if node.type == "for_each":
            if not node.over:
                _issue(report, "error", "FOR_EACH_OVER_MISSING", "for_each 缺少 over", path, node_id)
            if not node.as_name or not SCRIPT_ID_RE.match(node.as_name):
                _issue(
                    report,
                    "error",
                    "FOR_EACH_AS_INVALID",
                    "for_each.as 必须是合法变量名",
                    path,
                    node_id,
                )
    elif node.type == "log":
        if not node.with_params.get("message"):
            _issue(report, "error", "LOG_MESSAGE_MISSING", "log 节点缺少 message", path, node_id)
    elif node.type in {"if", "repeat", "wait_until"}:
        _issue(
            report,
            "warning",
            "NODE_NOT_IMPLEMENTED",
            f"{node.type} 已预留，dry-run 暂不支持",
            path,
            node_id,
        )

    if node.on_error and node.on_error not in ALLOWED_ON_ERROR:
        _issue(
            report,
            "error",
            "ON_ERROR_INVALID",
            f"节点 on_error 不支持: {node.on_error}",
            path,
            node_id,
        )
    _scan_secret(node.with_params, report, path, node_id)
    for child in node.nodes:
        _validate_node(report, plan, child, bundle)


def _validate_plan(report: ValidationReport, plan: Plan, bundle: ScenarioBundle) -> None:
    path = plan.source_path
    if not SCRIPT_ID_RE.match(plan.id):
        _issue(
            report,
            "error",
            "PLAN_ID_INVALID",
            f"计划 id 只能用小写字母/数字/下划线: {plan.id}",
            path,
        )
    if not plan.name.strip():
        _issue(report, "error", "PLAN_NAME_MISSING", "计划缺少 name", path)
    if plan.version <= 0:
        _issue(report, "error", "PLAN_VERSION_INVALID", "计划 version 必须 > 0", path)
    if plan.concurrency != 1:
        _issue(
            report,
            "error",
            "PLAN_CONCURRENCY_UNSUPPORTED",
            "只支持串行计划（concurrency: 1）",
            path,
        )
    if not plan.snapshot:
        _issue(
            report,
            "error",
            "PLAN_SNAPSHOT_REQUIRED",
            "计划必须启用 snapshot: true",
            path,
        )
    if not plan.nodes:
        _issue(report, "error", "PLAN_NODES_EMPTY", "计划没有节点", path)
        return

    seen_ids: set[str] = set()
    for node in _iter_nodes(plan.nodes):
        if node.id:
            if node.id in seen_ids:
                _issue(
                    report,
                    "error",
                    "NODE_ID_DUPLICATE",
                    f"计划节点 id 重复: {node.id}",
                    path,
                    node.id,
                )
            seen_ids.add(node.id)
    # _validate_node 会递归子节点；这里只从顶层进入，避免重复校验。
    for node in plan.nodes:
        _validate_node(report, plan, node, bundle)

    defaults = _as_dict(plan.defaults)
    if "on_error" in defaults and defaults["on_error"] not in ALLOWED_ON_ERROR:
        _issue(
            report,
            "error",
            "ON_ERROR_INVALID",
            f"defaults.on_error 不支持: {defaults['on_error']}",
            path,
        )
    if "max_consecutive_failures" in defaults:
        max_failures = _as_int(defaults.get("max_consecutive_failures"), 0)
        if max_failures < 1:
            _issue(
                report,
                "error",
                "MAX_FAILURES_INVALID",
                "max_consecutive_failures 必须 >= 1",
                path,
            )
    trigger = _as_dict(plan.trigger)
    trigger_type = str(trigger.get("type") or "manual")
    if trigger_type not in {"manual", "schedule"}:
        _issue(report, "error", "TRIGGER_INVALID", f"trigger.type 不支持: {trigger_type}", path)


def _check_plan_cycles(report: ValidationReport, bundle: ScenarioBundle) -> None:
    graph = {plan_id: _plan_refs(plan) for plan_id, plan in bundle.plans.items()}
    visiting: set[str] = set()
    done: set[str] = set()

    def visit(plan_id: str, stack: list[str]) -> None:
        if plan_id in done:
            return
        if plan_id in visiting:
            cycle = " -> ".join(stack + [plan_id])
            _issue(
                report,
                "error",
                "PLAN_REF_CYCLE",
                f"计划引用循环: {cycle}",
                bundle.plans[plan_id].source_path,
                plan_id,
            )
            return
        visiting.add(plan_id)
        for ref in graph.get(plan_id, []):
            if ref in graph:
                visit(ref, stack + [plan_id])
        visiting.discard(plan_id)
        done.add(plan_id)

    for plan_id in graph:
        visit(plan_id, [])


def validate_bundle(
    bundle: ScenarioBundle,
    templates_dir: Path | str | None = None,
) -> ValidationReport:
    """校验加载后的 bundle，返回错误/警告；不执行脚本。"""
    report = ValidationReport(list(bundle.issues))
    templates = Path(templates_dir) if templates_dir else None
    if templates is not None and not templates.exists():
        _issue(
            report,
            "warning",
            "TEMPLATES_DIR_MISSING",
            f"模板目录不存在: {templates}",
            str(templates),
        )

    for script in bundle.scripts.values():
        _validate_script(report, script, templates)
    for plan in bundle.plans.values():
        _validate_plan(report, plan, bundle)
    _check_plan_cycles(report, bundle)
    return report
