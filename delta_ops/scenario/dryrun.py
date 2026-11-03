"""dry-run：只遍历计划树，记录“将要做什么”，不发送任何输入。"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from .models import (
    AtomicScript,
    Plan,
    PlanNode,
    RunContext,
    RunSnapshot,
    ScenarioBundle,
    make_digest,
)


@dataclass
class DryRunEvent:
    depth: int
    kind: str
    label: str
    detail: str = ""
    ref: str = ""
    node_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "depth": self.depth,
            "kind": self.kind,
            "label": self.label,
            "detail": self.detail,
            "ref": self.ref,
            "node_id": self.node_id,
        }


@dataclass
class DryRunResult:
    ok: bool
    events: list[DryRunEvent] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    snapshot: RunSnapshot | None = None

    def format_text(self) -> str:
        lines: list[str] = []
        for event in self.events:
            indent = "  " * event.depth
            line = f"{indent}{event.kind.upper():<10} {event.label}"
            if event.detail:
                line += f"  {event.detail}"
            lines.append(line)
        if self.warnings:
            lines.append("")
            for warning in self.warnings:
                lines.append(f"[WARN] {warning}")
        if self.errors:
            lines.append("")
            for error in self.errors:
                lines.append(f"[ERROR] {error}")
        if self.snapshot:
            versions = ", ".join(
                f"{key}@v{value}" for key, value in sorted(self.snapshot.script_versions.items())
            )
            lines.append("")
            lines.append(
                f"SNAPSHOT plan={self.snapshot.plan_id}@v{self.snapshot.plan_version} "
                f"scripts=[{versions}] preset={self.snapshot.preset_id}"
            )
        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "events": [event.to_dict() for event in self.events],
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "snapshot": self.snapshot.to_dict() if self.snapshot else None,
        }


def _iter_nodes(nodes: list[PlanNode]):
    for node in nodes:
        yield node
        yield from _iter_nodes(node.nodes)


def _collect_script_refs(plan: Plan, bundle: ScenarioBundle, seen_plans: set[str] | None = None) -> set[str]:
    seen_plans = set() if seen_plans is None else seen_plans
    if plan.id in seen_plans:
        return set()
    seen_plans.add(plan.id)
    refs: set[str] = set()
    for node in _iter_nodes(plan.nodes):
        if node.type == "script" and node.ref:
            refs.add(node.ref)
        elif node.type == "plan" and node.ref in bundle.plans:
            refs.update(_collect_script_refs(bundle.plans[node.ref], bundle, seen_plans))
    return refs


def build_snapshot(
    plan: Plan,
    bundle: ScenarioBundle,
    context: RunContext,
    preset_id: str = "default",
) -> RunSnapshot:
    script_refs = sorted(_collect_script_refs(plan, bundle))
    script_versions: dict[str, int] = {}
    script_digests: dict[str, str] = {}
    for script_id in script_refs:
        script = bundle.scripts.get(script_id)
        if script is None:
            continue
        script_versions[script_id] = script.version
        script_digests[script_id] = make_digest(script.to_dict())
    preset = bundle.presets.get(preset_id, {})
    return RunSnapshot(
        plan_id=plan.id,
        plan_version=plan.version,
        plan_digest=make_digest(plan.to_dict()),
        script_versions=script_versions,
        script_digests=script_digests,
        preset_id=preset_id,
        preset_digest=make_digest(preset),
        context=context.snapshot(),
    )


def _short_detail(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    return text if len(text) <= 150 else text[:147] + "..."


def dry_run_plan(
    plan_id: str,
    bundle: ScenarioBundle,
    context: RunContext,
    preset_id: str = "default",
    max_events: int = 1000,
) -> DryRunResult:
    """按计划树遍历并输出事件；不做任何键鼠输入。"""
    plan = bundle.plans.get(plan_id)
    if plan is None:
        return DryRunResult(ok=False, errors=[f"计划不存在: {plan_id}"])

    events: list[DryRunEvent] = []
    errors: list[str] = []
    warnings: list[str] = []
    active_plans: set[str] = set()
    snapshot = build_snapshot(plan, bundle, context, preset_id)

    def add_event(depth: int, kind: str, label: str, detail: str = "", ref: str = "", node_id: str = "") -> bool:
        if len(events) >= max_events:
            errors.append(f"dry-run 事件超过上限 {max_events}，疑似无限循环")
            return False
        events.append(DryRunEvent(depth, kind, label, detail, ref, node_id))
        return True

    def visit_plan(current: Plan, current_context: RunContext, depth: int) -> bool:
        if current.id in active_plans:
            errors.append(f"计划引用循环: {current.id}")
            return False
        active_plans.add(current.id)
        if not add_event(depth, "plan", f"{current.name} ({current.id})", f"v{current.version}"):
            active_plans.discard(current.id)
            return False
        ok = True
        for index, node in enumerate(current.nodes):
            if not visit_node(node, current_context, depth + 1, index):
                ok = False
                break
        active_plans.discard(current.id)
        return ok

    def visit_node(node: PlanNode, current_context: RunContext, depth: int, index: int) -> bool:
        label = node.id or node.ref or f"{node.type}[{index}]"
        if node.type == "script":
            script = bundle.scripts.get(node.ref)
            if script is None:
                errors.append(f"脚本不存在: {node.ref}")
                return add_event(depth, "error", label, f"missing script {node.ref}")
            merged = dict(script.params)
            merged.update(current_context.params)
            merged.update(node.with_params)
            child = current_context.child(params=merged)
            if not add_event(depth, "script", f"{script.name} ({script.id})", f"v{script.version}", script.id, node.id):
                return False
            for step in script.steps:
                rendered = child.resolve(step.params)
                detail = _short_detail(rendered) if rendered else ""
                if not add_event(
                    depth + 1,
                    "step",
                    step.label or step.action,
                    f"{step.action} {detail}".strip(),
                    script.id,
                    step.id,
                ):
                    return False
            return True

        if node.type == "plan":
            nested = bundle.plans.get(node.ref)
            if nested is None:
                errors.append(f"计划不存在: {node.ref}")
                return add_event(depth, "error", label, f"missing plan {node.ref}")
            merged = dict(current_context.params)
            merged.update(node.with_params)
            return visit_plan(nested, current_context.child(params=merged), depth)

        if node.type == "group":
            if not add_event(depth, "group", label):
                return False
            for child_index, child in enumerate(node.nodes):
                if not visit_node(child, current_context, depth + 1, child_index):
                    return False
            return True

        if node.type == "for_each":
            collection = current_context.resolve(node.over)
            if not isinstance(collection, list):
                errors.append(f"for_each over 不是列表: {node.over}")
                return add_event(depth, "error", label, f"over={node.over}")
            if not add_event(depth, "for_each", label, f"over={node.over} count={len(collection)}"):
                return False
            for item in collection:
                item_context = current_context.child()
                if isinstance(item, dict):
                    item_context = item_context.child(account=item, variables={node.as_name: item})
                else:
                    item_context = item_context.child(variables={node.as_name: item})
                for child_index, child in enumerate(node.nodes):
                    if not visit_node(child, item_context, depth + 1, child_index):
                        return False
            return True

        if node.type == "log":
            message = current_context.resolve(node.with_params.get("message", ""))
            return add_event(depth, "log", label, str(message))

        if node.type in {"if", "repeat", "wait_until"}:
            warnings.append(f"{node.type} 节点尚未在 P1 dry-run 中实现: {label}")
            return add_event(depth, "warn", label, f"unsupported {node.type}")

        errors.append(f"未知节点类型: {node.type}")
        return add_event(depth, "error", label, f"unknown type {node.type}")

    visit_plan(plan, context, 0)
    return DryRunResult(
        ok=not errors,
        events=events,
        errors=errors,
        warnings=warnings,
        snapshot=snapshot,
    )
