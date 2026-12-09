"""Deterministic validation repair loop with targeted patching and anti-cheat guards."""

from __future__ import annotations

import json
import time
from typing import Any

from pydantic import ValidationError

from studio.agents.core import _record_telemetry
from studio.config import StudioSettings
from studio.ea.diagrams import render_deployment_diagram, render_er_diagram, render_process_flowchart
from studio.ea.schemas import (
    Application,
    ArchitectState,
    ArchitectureModel,
    Assumption,
    Capability,
    DataEntity,
    InfrastructureComponent,
    Integration,
    LayerPatchOutput,
    PatchElementType,
    PatchOperation,
    Process,
    RepairRoundTelemetry,
    RepairRunSummary,
    ResponsibleLayer,
    Risk,
    SecurityControl,
    ValidationIssue,
    ValidationReport,
    ValidationStage,
)
from studio.ea.validators import _check_referential_integrity, validate_architecture_model
from studio.llm.client import StudioLLMClient
from studio.metrics import append_audit_entry
from studio.schemas import AuditEntry

UPSTREAM_REPAIR_ORDER: tuple[ResponsibleLayer, ...] = (
    "orchestrator",
    "business_arch",
    "business_process",
    "software_arch",
    "data_arch",
    "cloud_infra",
    "security_arch",
    "report_exporter",
)

_MVP_SKIPPED_LAYERS: frozenset[ResponsibleLayer] = frozenset({"cloud_infra", "security_arch"})

_ALLOWED_TYPES_BY_LAYER: dict[ResponsibleLayer, frozenset[PatchElementType]] = {
    "orchestrator": frozenset({"assumption"}),
    "business_arch": frozenset({"capability"}),
    "business_process": frozenset({"process"}),
    "software_arch": frozenset({"application", "integration"}),
    "data_arch": frozenset({"data_entity"}),
    "cloud_infra": frozenset({"infrastructure_component"}),
    "security_arch": frozenset({"security_control", "risk"}),
    "report_exporter": frozenset(),
}

_ELEMENT_COLLECTION_ATTR: dict[PatchElementType, tuple[str, Any]] = {
    "capability": ("capabilities", Capability),
    "process": ("processes", Process),
    "application": ("applications", Application),
    "data_entity": ("data_entities", DataEntity),
    "integration": ("integrations", Integration),
    "infrastructure_component": ("infrastructure_components", InfrastructureComponent),
    "security_control": ("security_controls", SecurityControl),
    "risk": ("risks", Risk),
    "assumption": ("assumptions", Assumption),
}

_ADDITIVE_CONTAINER_FIELDS: dict[PatchElementType, frozenset[str]] = {
    "capability": frozenset({"requirement_ids"}),
    "application": frozenset({"capability_ids", "integration_ids"}),
    "infrastructure_component": frozenset({"hosted_application_ids"}),
    "security_control": frozenset({"protects_asset_ids", "requirement_ids"}),
}

_SENSITIVITY_RANK: dict[str, int] = {
    "public": 0,
    "internal": 1,
    "confidential": 2,
    "restricted": 3,
}


def _layer_max_tokens(layer: ResponsibleLayer, settings: StudioSettings) -> int:
    mapping = {
        "orchestrator": settings.orchestrator_max_output_tokens,
        "business_arch": settings.business_arch_max_output_tokens,
        "business_process": settings.business_process_max_output_tokens,
        "software_arch": settings.software_arch_max_output_tokens,
        "data_arch": settings.data_arch_max_output_tokens,
        "cloud_infra": settings.cloud_infra_max_output_tokens,
        "security_arch": settings.security_arch_max_output_tokens,
    }
    return int(mapping.get(layer, settings.max_output_tokens))


def _issue_signatures(report: ValidationReport) -> set[tuple[str, tuple[str, ...], str]]:
    return {
        (iss.validator_name, tuple(sorted(iss.element_ids)), iss.responsible_layer)
        for iss in report.issues
        if iss.severity == "error"
    }


def _fields_to_dict(op: PatchOperation) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for pf in op.fields:
        if pf.value_list is not None:
            out[pf.field] = list(pf.value_list)
        elif pf.value_bool is not None:
            out[pf.field] = pf.value_bool
        elif pf.value_str is not None:
            out[pf.field] = pf.value_str
    return out


def _is_weakening_update(
    *,
    existing_obj: Any,
    updates: dict[str, Any],
    element_type: PatchElementType,
) -> str | None:
    """Reject anti-cheat field modifications that weaken validator checks without real fixes."""
    if element_type == "data_entity":
        if "sensitivity_level" in updates:
            old_rank = _SENSITIVITY_RANK.get(str(getattr(existing_obj, "sensitivity_level", "internal")), 1)
            new_rank = _SENSITIVITY_RANK.get(str(updates["sensitivity_level"]), 1)
            if new_rank < old_rank:
                return f"Cannot downgrade sensitivity_level on '{existing_obj.id}' from '{existing_obj.sensitivity_level}' to '{updates['sensitivity_level']}'."
        if updates.get("is_sensitive") is False and getattr(existing_obj, "marked_sensitive", lambda: False)():
            return f"Cannot set is_sensitive=False on sensitive DataEntity '{existing_obj.id}'."

    if updates.get("needs_verification") is False:
        new_src = str(updates.get("source_ref") if "source_ref" in updates else (getattr(existing_obj, "source_ref", "") or "")).strip()
        if not new_src:
            return f"Cannot set needs_verification=False on '{existing_obj.id}' without supplying source_ref."

    if element_type == "assumption" and updates.get("confirmed_by_user") is True and not getattr(existing_obj, "confirmed_by_user", False):
        return f"Automated repair cannot set confirmed_by_user=True on Assumption '{existing_obj.id}'."

    return None


def _is_additive_container_update(
    *,
    existing_obj: Any,
    updates: dict[str, Any],
    element_type: PatchElementType,
    scope_ids: set[str],
) -> bool:
    """Allow updating a layer-owned container list ONLY by appending `scope_ids` without dropping items."""
    allowed_fields = _ADDITIVE_CONTAINER_FIELDS.get(element_type, frozenset())
    if not updates or not set(updates).issubset(allowed_fields):
        return False
    for field_name, new_val in updates.items():
        if not isinstance(new_val, list):
            return False
        old_list = list(getattr(existing_obj, field_name, []) or [])
        if not all(item in new_val for item in old_list):
            return False
        added = [item for item in new_val if item not in old_list]
        if not added or any(item not in scope_ids for item in added):
            return False
    return True


def apply_layer_patch(
    model: ArchitectureModel,
    *,
    layer: ResponsibleLayer,
    patch: LayerPatchOutput,
    layer_issues: list[ValidationIssue],
) -> tuple[ArchitectureModel, int, list[str]]:
    """Deterministically apply a targeted patch, rejecting cheating, out-of-scope, or dangling edits."""
    scope_ids = {eid for iss in layer_issues for eid in iss.element_ids if eid}
    duplicate_ids = {
        eid
        for iss in layer_issues
        if iss.validator_name == "referential_integrity" and "duplicate" in iss.message.lower()
        for eid in iss.element_ids
    }
    allowed_types = _ALLOWED_TYPES_BY_LAYER.get(layer, frozenset())

    candidate = model.model_copy(deep=True)
    before_ref_errors = len(_check_referential_integrity(model))
    all_existing_ids = {elem.id for _lyr, elem in model.all_elements()}

    applied = 0
    rejections: list[str] = []

    for op in patch.operations:
        if op.element_type == "requirement":
            rejections.append(f"Rejected patch on Requirement '{op.element_id}': repairs may never edit or delete Requirements.")
            continue

        if op.element_type not in allowed_types:
            rejections.append(
                f"Rejected '{op.action}' on '{op.element_type}:{op.element_id}': layer '{layer}' does not own this type."
            )
            continue

        attr_name, model_cls = _ELEMENT_COLLECTION_ATTR[op.element_type]
        collection: list[Any] = list(getattr(candidate, attr_name))
        updates = _fields_to_dict(op)

        if op.action == "remove":
            if op.element_id not in scope_ids:
                rejections.append(f"Rejected remove of out-of-scope '{op.element_id}'.")
                continue
            if op.element_type in {"capability", "application", "data_entity"} and op.element_id not in duplicate_ids:
                rejections.append(
                    f"Rejected remove of '{op.element_type}:{op.element_id}': removing core entities to dodge checks is disallowed."
                )
                continue
            new_coll = [item for item in collection if item.id != op.element_id]
            if len(new_coll) == len(collection):
                rejections.append(f"Rejected remove: '{op.element_id}' not found in '{attr_name}'.")
                continue
            setattr(candidate, attr_name, new_coll)
            applied += 1
            continue

        if op.action == "add":
            if op.element_id in all_existing_ids or any(item.id == op.element_id for item in collection):
                rejections.append(f"Rejected add: element ID '{op.element_id}' already exists.")
                continue
            try:
                new_item = model_cls(id=op.element_id, **updates)
            except ValidationError as exc:
                rejections.append(f"Rejected invalid add '{op.element_id}': {exc}")
                continue
            collection.append(new_item)
            setattr(candidate, attr_name, collection)
            all_existing_ids.add(op.element_id)
            applied += 1
            continue

        # action == "update"
        idx = next((i for i, item in enumerate(collection) if item.id == op.element_id), None)
        if idx is None:
            rejections.append(f"Rejected update: '{op.element_id}' not found in '{attr_name}'.")
            continue
        existing = collection[idx]

        in_direct_scope = op.element_id in scope_ids
        additive_ref_ok = _is_additive_container_update(
            existing_obj=existing,
            updates=updates,
            element_type=op.element_type,
            scope_ids=scope_ids,
        )
        if not in_direct_scope and not additive_ref_ok:
            rejections.append(f"Rejected update of out-of-scope element '{op.element_id}'.")
            continue

        cheat_reason = _is_weakening_update(existing_obj=existing, updates=updates, element_type=op.element_type)
        if cheat_reason:
            rejections.append(f"Rejected anti-cheat update: {cheat_reason}")
            continue

        try:
            merged_dict = existing.model_dump()
            merged_dict.update(updates)
            updated_obj = model_cls.model_validate(merged_dict)
        except ValidationError as exc:
            rejections.append(f"Rejected invalid update on '{op.element_id}': {exc}")
            continue

        collection[idx] = updated_obj
        setattr(candidate, attr_name, collection)
        applied += 1

    if applied == 0:
        return model, 0, rejections

    # Roll back if patch introduces new dangling or duplicate IDs
    after_ref_issues = _check_referential_integrity(candidate)
    if len(after_ref_issues) > before_ref_errors:
        dangling_msgs = "; ".join(iss.message for iss in after_ref_issues)
        rejections.append(f"Rejected patch because it created referential integrity errors: {dangling_msgs}")
        return model, 0, rejections

    # Re-render deterministic Mermaid diagrams when relevant collections changed
    if layer == "business_process":
        updated_procs = [
            p.model_copy(update={"mermaid_diagram": render_process_flowchart(p)}) if p.structured_steps else p
            for p in candidate.processes
        ]
        candidate = candidate.model_copy(update={"processes": updated_procs})
    elif layer == "data_arch" and candidate.data_entities:
        candidate = candidate.model_copy(
            update={"data_er_diagram": render_er_diagram(candidate.data_entities, candidate.entity_relationships)}
        )
    elif layer in {"cloud_infra", "software_arch"} and (candidate.infrastructure_components or candidate.applications):
        candidate = candidate.model_copy(
            update={
                "deployment_diagram": render_deployment_diagram(
                    candidate.infrastructure_components,
                    candidate.applications,
                    candidate.integrations,
                )
            }
        )

    return candidate, applied, rejections


def _build_targeted_repair_prompt(
    *,
    layer: ResponsibleLayer,
    model: ArchitectureModel,
    layer_issues: list[ValidationIssue],
) -> str:
    """Build minimal prompt containing ONLY layer issues, affected elements, and valid reference IDs."""
    scope_ids = {eid for iss in layer_issues for eid in iss.element_ids}
    involved_elements: list[dict[str, Any]] = []
    for _lyr, elem in model.all_elements():
        if elem.id in scope_ids:
            involved_elements.append(elem.model_dump())

    # Include layer containers when fixing additive mappings (e.g., hosting/controls/capabilities)
    layer_containers: list[dict[str, Any]] = []
    for elem_type in _ALLOWED_TYPES_BY_LAYER.get(layer, frozenset()):
        attr_name, _cls = _ELEMENT_COLLECTION_ATTR[elem_type]
        for obj in getattr(model, attr_name, []):
            if obj.id not in scope_ids:
                layer_containers.append(obj.model_dump())

    allowed_refs = {
        "requirement_ids": [r.id for r in model.requirements],
        "capability_ids": [c.id for c in model.capabilities],
        "application_ids": [a.id for a in model.applications],
        "data_entity_ids": [d.id for d in model.data_entities],
        "integration_ids": [i.id for i in model.integrations],
        "infrastructure_ids": [inf.id for inf in model.infrastructure_components],
    }

    return (
        f"TARGET_LAYER: {layer}\n"
        f"OPEN_ISSUES: {json.dumps([i.model_dump() for i in layer_issues])}\n"
        f"INVOLVED_ELEMENTS: {json.dumps(involved_elements)}\n"
        f"EXISTING_LAYER_CONTAINERS: {json.dumps(layer_containers[:8])}\n"
        f"ALLOWED_VALID_IDS: {json.dumps(allowed_refs)}\n"
    )


def validation_repair_loop_node(
    state: ArchitectState,
    llm: StudioLLMClient,
    settings: StudioSettings | None = None,
) -> dict[str, Any]:
    """Run upstream-first, scoped validation repair loop honoring rounds, budgets, and PIPELINE_MODE."""
    cfg = settings or llm.settings
    pipeline_mode = state.get("pipeline_mode") or cfg.pipeline_mode
    val_stage: ValidationStage = "mvp" if pipeline_mode == "mvp" else "full"
    max_rounds = max(0, int(state.get("max_validation_rounds", cfg.max_validation_rounds)))
    token_budget = int(state.get("token_budget", cfg.token_budget))
    max_cost_usd = float(state.get("max_cost_usd", cfg.max_cost_usd))

    model = ArchitectureModel.model_validate(state.get("architecture_model") or {})
    extra_issues = [ValidationIssue.model_validate(i) for i in (state.get("pending_diagram_issues") or [])]

    report = validate_architecture_model(model, stage=val_stage, use_mermaid_cli=False, extra_issues=extra_issues)
    issues_initial = len([i for i in report.issues if i.severity == "error"])
    tokens_used = int(state.get("tokens_used", 0))
    telemetry = list(state.get("agent_telemetry") or [])
    running_cost = round(sum(float(t.get("estimated_cost_usd", 0.0)) for t in telemetry), 6)
    logs = list(state.get("agent_logs") or [])
    repair_history: list[dict[str, Any]] = list(state.get("repair_history") or [])

    rounds_used = 0
    stopped_reason = "passed_initial_validation" if report.passed else ""

    if not report.passed and max_rounds == 0:
        stopped_reason = "max_validation_rounds_zero"

    for rnd in range(1, max_rounds + 1):
        if report.passed:
            stopped_reason = "validation_passed"
            break
        if tokens_used >= token_budget:
            stopped_reason = "token_budget_exhausted"
            break
        if max_cost_usd > 0 and running_cost >= max_cost_usd:
            stopped_reason = "cost_budget_exhausted"
            break

        rnd_t0 = time.perf_counter()
        before_sigs = _issue_signatures(report)
        issues_before = len([i for i in report.issues if i.severity == "error"])
        repaired_in_round: set[ResponsibleLayer] = set()
        layers_repaired_order: list[str] = []
        round_rejections: list[str] = []
        round_calls = 0
        round_tokens = 0
        round_cost = 0.0

        for layer in UPSTREAM_REPAIR_ORDER:
            if layer in repaired_in_round:
                continue
            if pipeline_mode == "mvp" and layer in _MVP_SKIPPED_LAYERS:
                continue
            layer_issues = [i for i in report.issues if i.severity == "error" and i.responsible_layer == layer]
            if not layer_issues:
                continue
            if tokens_used >= token_budget or (max_cost_usd > 0 and running_cost >= max_cost_usd):
                stopped_reason = "budget_exhausted"
                break

            # Enforce max 1 repair call per layer per round
            repaired_in_round.add(layer)
            t_call = time.perf_counter()
            prompt = _build_targeted_repair_prompt(layer=layer, model=model, layer_issues=layer_issues)
            sys_prompt = (
                f"You are the {layer} repair agent. Return a minimal structured patch (add/update) fixing ONLY "
                "the listed open issues using valid existing IDs. Never delete Requirements, never weaken "
                "sensitivity or verification flags, and never touch unrelated elements."
            )
            try:
                patch_out, tok = llm.generate_structured(
                    role="ea_layer_repair",
                    system_prompt=sys_prompt,
                    user_prompt=prompt,
                    response_model=LayerPatchOutput,
                    max_output_tokens_override=_layer_max_tokens(layer, cfg),
                )
            except (ValidationError, ValueError, TypeError, json.JSONDecodeError) as exc:
                round_rejections.append(f"{layer}: repair call invalid ({exc})")
                continue

            round_calls += 1
            round_tokens += tok
            tokens_used += tok
            temp_state = {**state, "agent_telemetry": telemetry}
            telemetry = _record_telemetry(
                temp_state,  # type: ignore[arg-type]
                agent=f"repair_{layer}",
                llm=llm,
                tokens=tok,
                elapsed_ms=(time.perf_counter() - t_call) * 1000.0,
                round_number=rnd,
            )
            call_cost = float(telemetry[-1].get("estimated_cost_usd", 0.0))
            round_cost += call_cost
            running_cost = round(running_cost + call_cost, 6)

            model, applied_cnt, rejections = apply_layer_patch(
                model,
                layer=layer,
                patch=patch_out,
                layer_issues=layer_issues,
            )
            round_rejections.extend(rejections)
            if applied_cnt > 0:
                layers_repaired_order.append(layer)
                extra_issues = [i for i in extra_issues if i.responsible_layer != layer]
                # Re-validate immediately after upstream repair so downstream layers see remaining/new issues
                report = validate_architecture_model(
                    model,
                    stage=val_stage,
                    use_mermaid_cli=False,
                    extra_issues=extra_issues,
                )

        report = validate_architecture_model(
            model,
            stage=val_stage,
            use_mermaid_cli=False,
            extra_issues=extra_issues,
        )
        after_sigs = _issue_signatures(report)
        issues_after = len([i for i in report.issues if i.severity == "error"])
        rounds_used = rnd

        round_rec = RepairRoundTelemetry(
            round_number=rnd,
            issues_before=issues_before,
            issues_after=issues_after,
            layers_repaired=layers_repaired_order,
            rejected_patches=round_rejections,
            calls=round_calls,
            tokens=round_tokens,
            cost_usd=round(round_cost, 6),
            latency_ms=round((time.perf_counter() - rnd_t0) * 1000.0, 2),
        )
        repair_history.append(round_rec.model_dump())
        logs.append(
            f"Validation Repair Round {rnd}: issues {issues_before} -> {issues_after}, "
            f"layers={layers_repaired_order or ['none']}, calls={round_calls}, tokens={round_tokens}."
        )

        if report.passed:
            stopped_reason = "validation_passed"
            break
        if after_sigs == before_sigs:
            stopped_reason = "no_progress_early_stop"
            logs.append("Validation Repair: No progress detected; stopping early to preserve quota.")
            break
    else:
        if not report.passed and not stopped_reason:
            stopped_reason = "max_validation_rounds_exhausted"

    issues_remaining = len([i for i in report.issues if i.severity == "error"])
    summary = RepairRunSummary(
        rounds_used=rounds_used,
        issues_initial=issues_initial,
        issues_fixed=max(0, issues_initial - issues_remaining),
        issues_remaining=issues_remaining,
        stopped_reason=stopped_reason or ("validation_passed" if report.passed else "validation_open_issues"),
    )

    final_stage = "validation_passed" if report.passed else "validation_open_issues"
    is_mock = llm.is_demo
    append_audit_entry(
        AuditEntry(
            run_id=state.get("run_id", "ea_run"),
            pack_id=state.get("industry_id", "ecommerce"),
            profile_id=state.get("profile_id", "apex_ecommerce"),
            actor="validation_repair_loop",
            action=final_stage,
            details=(
                f"rounds={summary.rounds_used}, initial={summary.issues_initial}, "
                f"fixed={summary.issues_fixed}, remaining={summary.issues_remaining}, reason={summary.stopped_reason}"
            ),
            mode="MOCK" if is_mock else "gemini",
        )
    )

    return {
        "architecture_model": model.model_dump(),
        "validation_report": report.model_dump(),
        "validation_round": rounds_used,
        "repair_history": repair_history,
        "repair_summary": summary.model_dump(),
        "tokens_used": tokens_used,
        "cost_usd": running_cost,
        "agent_telemetry": telemetry,
        "agent_logs": logs,
        "checkpoint_stage": final_stage,
        "ready_for_export": bool(report.passed),
    }
