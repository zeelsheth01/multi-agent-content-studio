"""LangGraph StateGraph implementing the bounded self-correction loop and human checkpoints."""

from __future__ import annotations

import time
import uuid
from pathlib import Path
from typing import Any, Callable, Literal

from langgraph.graph import END, START, StateGraph

from studio.agents.core import (
    designer_node,
    editor_node,
    manager_node,
    publisher_node,
    researcher_node,
    reviewer_node,
    strategist_node,
    writer_node,
)
from studio.config import StudioSettings
from studio.ea.agents import (
    business_architecture_node,
    business_process_node,
    cloud_infra_node,
    data_architecture_node,
    orchestrator_node,
    security_architecture_node,
    software_architecture_node,
    validate_architecture_stage_node,
    validate_business_process_node,
)
from studio.ea.exporter import export_ea_bundle
from studio.ea.repair import validation_repair_loop_node
from studio.ea.review import resolve_ea_final_checkpoint, review_revision_loop_node
from studio.ea.schemas import ArchitectState, ArchitectureModel, AudienceMode, PipelineMode
from studio.ea.templates import IndustryId
from studio.llm.client import StudioLLMClient
from studio.metrics import append_audit_entry, append_run_log, record_run_metric
from studio.schemas import AgentCallTelemetry, AuditEntry, PackId, RunMetric, StudioState


def should_revise(state: StudioState, settings: StudioSettings) -> Literal["writer", "designer"]:
    """Decide whether Reviewer loops back to Writer or proceeds to Designer."""
    reviewer = state.get("reviewer_result") or {}
    approved = bool(reviewer.get("approved", False))
    rev_round = int(state.get("revision_round", 0))
    max_rev = int(state.get("max_revisions", settings.max_revision_rounds))
    tokens_used = int(state.get("tokens_used", 0))
    token_budget = int(state.get("token_budget", settings.token_budget))

    if not approved and rev_round < max_rev and tokens_used < token_budget:
        return "writer"
    return "designer"


def build_studio_graph(settings: StudioSettings):
    """Compile the LangGraph workflow connecting all 8 core agents with the Reviewer loop."""
    llm = StudioLLMClient(settings)
    graph = StateGraph(StudioState)

    graph.add_node("manager", lambda s: manager_node(s, llm))
    graph.add_node("researcher", lambda s: researcher_node(s, llm, settings))
    graph.add_node("strategist", lambda s: strategist_node(s, llm))
    graph.add_node("writer", lambda s: writer_node(s, llm))
    graph.add_node("editor", lambda s: editor_node(s, llm))
    graph.add_node("reviewer", lambda s: reviewer_node(s, llm))
    graph.add_node("designer", lambda s: designer_node(s, llm))
    graph.add_node("publisher", publisher_node)

    def entry_router(state: StudioState) -> Literal["manager", "researcher"]:
        # Resume directly at Researcher after human topic selection
        if state.get("manager_plan") and state.get("selected_idea_id"):
            return "researcher"
        return "manager"

    def after_manager_router(state: StudioState) -> Literal["researcher", "__end__"]:
        if state.get("checkpoint_stage") == "awaiting_topic_approval":
            return "__end__"
        return "researcher"

    def after_reviewer_router(state: StudioState) -> Literal["writer", "designer"]:
        return should_revise(state, settings)

    graph.add_conditional_edges(
        START,
        entry_router,
        {"manager": "manager", "researcher": "researcher"},
    )
    graph.add_conditional_edges(
        "manager",
        after_manager_router,
        {"researcher": "researcher", "__end__": END},
    )
    graph.add_edge("researcher", "strategist")
    graph.add_edge("strategist", "writer")
    graph.add_edge("writer", "editor")
    graph.add_edge("editor", "reviewer")
    graph.add_conditional_edges(
        "reviewer",
        after_reviewer_router,
        {"writer": "writer", "designer": "designer"},
    )
    graph.add_edge("designer", "publisher")
    graph.add_edge("publisher", END)

    return graph.compile()


def create_initial_state(
    *,
    brief: str,
    pack_id: PackId,
    profile_id: str,
    settings: StudioSettings,
    analytics_context: list[str] | None = None,
    require_human_checkpoints: bool = True,
) -> StudioState:
    """Build initial shared StudioState for a new content package run."""
    run_id = f"run_{uuid.uuid4().hex[:8]}"
    return StudioState(
        run_id=run_id,
        brief=brief,
        pack_id=pack_id,
        profile_id=profile_id,
        selected_idea_id="",
        analytics_context=analytics_context or [],
        require_human_checkpoints=require_human_checkpoints,
        checkpoint_stage="",
        max_revisions=settings.max_revision_rounds,
        pass_threshold=settings.review_pass_threshold,
        token_budget=settings.token_budget,
        tokens_used=0,
        revision_round=0,
        grounding_dropped=False,
        score_history=[],
        agent_logs=[],
        agent_telemetry=[],
    )


def _persist_run_telemetry(final_state: StudioState, settings: StudioSettings, elapsed: float) -> None:
    scores = final_state.get("score_history") or [0]
    fact_report = final_state.get("fact_check_report") or {}
    tokens = int(final_state.get("tokens_used", 0))
    raw_telemetry = final_state.get("agent_telemetry") or []
    telemetry_items = [AgentCallTelemetry.model_validate(item) for item in raw_telemetry]
    is_mock = settings.use_demo_mode()
    if telemetry_items:
        est_cost = round(sum(item.estimated_cost_usd for item in telemetry_items), 6)
    else:
        model_key = "mock" if is_mock else settings.gemini_model
        est_cost = settings.estimate_cost_usd(model_key, tokens)

    metric = RunMetric(
        run_id=final_state["run_id"],
        pack_id=final_state["pack_id"],
        profile_id=final_state["profile_id"],
        brief=final_state["brief"],
        mode="demo" if is_mock else "gemini",
        revision_rounds=len(scores),
        initial_score=int(scores[0]),
        final_score=int(scores[-1]),
        traceable_fact_ratio=float(fact_report.get("traceable_fact_ratio", 1.0)),
        estimated_tokens=tokens,
        estimated_cost_usd=est_cost,
        duration_seconds=round(elapsed, 2),
        human_approved=not bool(final_state.get("require_human_checkpoints", True)),
        agent_telemetry=telemetry_items,
    )
    record_run_metric(metric)
    append_run_log(
        {
            "run_id": metric.run_id,
            "timestamp": metric.timestamp,
            "mode": "MOCK" if is_mock else "gemini",
            "pack_id": metric.pack_id,
            "profile_id": metric.profile_id,
            "revision_rounds": metric.revision_rounds,
            "initial_score": metric.initial_score,
            "final_score": metric.final_score,
            "traceable_fact_ratio": metric.traceable_fact_ratio,
            "total_tokens": metric.estimated_tokens,
            "total_cost_usd": metric.estimated_cost_usd,
            "total_retries": sum(item.retries for item in telemetry_items),
            "duration_seconds": metric.duration_seconds,
            "grounding_dropped": bool(final_state.get("grounding_dropped", False)),
            "agents": [item.model_dump() for item in telemetry_items],
        }
    )
    append_audit_entry(
        AuditEntry(
            run_id=final_state["run_id"],
            pack_id=final_state["pack_id"],
            profile_id=final_state["profile_id"],
            actor="studio_graph",
            action="core_pipeline_finished",
            details=f"Score {metric.initial_score} -> {metric.final_score} in {metric.revision_rounds} round(s).",
        )
    )


def _execute_graph(
    app: Any,
    init_state: StudioState,
    on_node_update: Callable[[str, StudioState], None] | None = None,
) -> StudioState:
    if on_node_update is None:
        return app.invoke(init_state)
    merged: StudioState = dict(init_state)  # type: ignore[assignment]
    for update in app.stream(init_state, stream_mode="updates"):
        if isinstance(update, dict):
            for node_name, delta in update.items():
                if isinstance(delta, dict):
                    merged.update(delta)  # type: ignore[typeddict-item]
                on_node_update(str(node_name), merged)
    return merged


def run_core_ideation(
    *,
    brief: str,
    pack_id: PackId,
    profile_id: str,
    settings: StudioSettings,
    analytics_context: list[str] | None = None,
    require_human_checkpoints: bool = True,
    on_node_update: Callable[[str, StudioState], None] | None = None,
) -> StudioState:
    """Run Manager ideation (stops for topic approval if checkpoints enabled, else runs full graph)."""
    t0 = time.perf_counter()
    app = build_studio_graph(settings)
    init_state = create_initial_state(
        brief=brief,
        pack_id=pack_id,
        profile_id=profile_id,
        settings=settings,
        analytics_context=analytics_context,
        require_human_checkpoints=require_human_checkpoints,
    )
    out: StudioState = _execute_graph(app, init_state, on_node_update=on_node_update)
    if out.get("checkpoint_stage") != "awaiting_topic_approval":
        _persist_run_telemetry(out, settings, time.perf_counter() - t0)
    return out


def run_core_production(
    state: StudioState,
    selected_idea_id: str,
    settings: StudioSettings,
    on_node_update: Callable[[str, StudioState], None] | None = None,
) -> StudioState:
    """Resume from Manager checkpoint with human-approved topic idea through Publisher."""
    t0 = time.perf_counter()
    resumed: StudioState = dict(state)  # type: ignore[assignment]
    resumed["selected_idea_id"] = selected_idea_id
    resumed["checkpoint_stage"] = "running_pipeline"
    logs = list(resumed.get("agent_logs") or [])
    logs.append(f"Human Checkpoint: Approved topic '{selected_idea_id}'.")
    resumed["agent_logs"] = logs

    append_audit_entry(
        AuditEntry(
            run_id=resumed["run_id"],
            pack_id=resumed["pack_id"],
            profile_id=resumed["profile_id"],
            actor="human_user",
            action="topic_approved",
            details=f"Selected topic idea {selected_idea_id}.",
        )
    )

    app = build_studio_graph(settings)
    out: StudioState = _execute_graph(app, resumed, on_node_update=on_node_update)
    _persist_run_telemetry(out, settings, time.perf_counter() - t0)
    return out


# ---------------------------------------------------------------------------
# Enterprise Architect AI Workflow (Milestone 2: Orchestrator & Checkpoint 1)
# ---------------------------------------------------------------------------


def create_ea_initial_state(
    *,
    brief: str,
    industry_id: IndustryId,
    profile_id: str,
    settings: StudioSettings,
    audience_mode: AudienceMode = "both",
    pipeline_mode: PipelineMode = "full",
    require_human_checkpoints: bool = True,
) -> ArchitectState:
    """Build initial shared ArchitectState for an Enterprise Architect AI run."""
    return ArchitectState(
        run_id=f"ea_{uuid.uuid4().hex[:8]}",
        brief=brief,
        industry_id=industry_id,
        profile_id=profile_id,
        audience_mode=audience_mode,
        pipeline_mode=pipeline_mode,
        require_human_checkpoints=require_human_checkpoints,
        checkpoint_stage="",
        clarifying_questions=[],
        open_questions=[],
        user_answers={},
        assumptions_confirmed=False,
        rejected_assumption_ids=[],
        max_validation_rounds=settings.max_validation_rounds,
        validation_round=0,
        max_revisions=settings.max_revision_rounds,
        revision_round=0,
        max_review_rounds=settings.max_review_rounds,
        review_round=0,
        max_reviewer_calls_per_run=settings.max_reviewer_calls_per_run,
        reviewer_calls_used=0,
        pass_threshold=settings.review_pass_threshold,
        review_threshold=settings.review_threshold,
        token_budget=settings.token_budget,
        tokens_used=0,
        score_history=[],
        agent_logs=[],
        agent_telemetry=[],
        pending_diagram_issues=[],
        repair_history=[],
        repair_summary={},
        review_history=[],
        same_model_review=False,
        change_request_rounds_used=0,
        open_issues_banner=False,
        final_approval_record={},
        cost_usd=0.0,
        max_cost_usd=settings.max_cost_usd,
        ready_for_export=False,
    )


def _persist_ea_run_telemetry(final_state: ArchitectState, settings: StudioSettings, elapsed: float) -> None:
    """Persist EA run metrics & audit log with explicit `MOCK` tagging when demo mode is active."""
    report = final_state.get("validation_report") or {}
    scores = final_state.get("score_history") or [0]
    tokens = int(final_state.get("tokens_used", 0))
    raw_telemetry = final_state.get("agent_telemetry") or []
    telemetry_items = [AgentCallTelemetry.model_validate(item) for item in raw_telemetry]
    is_mock = settings.use_demo_mode()
    if telemetry_items:
        est_cost = round(sum(item.estimated_cost_usd for item in telemetry_items), 6)
    else:
        est_cost = settings.estimate_cost_usd("mock" if is_mock else settings.gemini_model, tokens)

    mode_label: Literal["MOCK", "gemini"] = "MOCK" if is_mock else "gemini"
    metric = RunMetric(
        run_id=final_state["run_id"],
        pack_id=final_state.get("industry_id", "ecommerce"),
        profile_id=final_state.get("profile_id", "apex_ecommerce"),
        brief=final_state.get("brief", ""),
        mode=mode_label,
        is_mock=is_mock,
        revision_rounds=int(final_state.get("validation_round", 0)),
        initial_score=int(scores[0]),
        final_score=int(scores[-1]),
        traceable_fact_ratio=float(report.get("requirement_coverage", 0.0)),
        estimated_tokens=tokens,
        estimated_cost_usd=est_cost,
        duration_seconds=round(elapsed, 2),
        human_approved=False,
        agent_telemetry=telemetry_items,
    )
    record_run_metric(metric)
    append_run_log(
        {
            "run_id": metric.run_id,
            "timestamp": metric.timestamp,
            "mode": mode_label,
            "is_mock": is_mock,
            "industry_id": metric.pack_id,
            "profile_id": metric.profile_id,
            "checkpoint_stage": final_state.get("checkpoint_stage", ""),
            "requirement_coverage": metric.traceable_fact_ratio,
            "total_tokens": metric.estimated_tokens,
            "total_cost_usd": metric.estimated_cost_usd,
            "duration_seconds": metric.duration_seconds,
            "agents": [item.model_dump() for item in telemetry_items],
        }
    )
    append_audit_entry(
        AuditEntry(
            run_id=final_state["run_id"],
            pack_id=metric.pack_id,
            profile_id=metric.profile_id,
            actor="ea_graph",
            action="ea_business_process_stage_finished",
            details=(
                f"Stage={final_state.get('checkpoint_stage', '')}, "
                f"req_coverage={metric.traceable_fact_ratio:.0%}"
            ),
            mode=mode_label,
        )
    )


def build_ea_graph(
    settings: StudioSettings,
    *,
    stop_after: Literal["business_and_process", "layers"] = "layers",
    enable_repair_loop: bool = False,
):
    """Compile the EA LangGraph workflow respecting `stop_after`, `PIPELINE_MODE`, and optional repair loop."""
    llm = StudioLLMClient(settings)
    graph = StateGraph(ArchitectState)
    graph.add_node("orchestrator", lambda s: orchestrator_node(s, llm, settings))
    graph.add_node("business_architecture", lambda s: business_architecture_node(s, llm, settings))
    graph.add_node("business_process", lambda s: business_process_node(s, llm, settings))
    graph.add_node("validate_business_process", validate_business_process_node)
    graph.add_node("software_architecture", lambda s: software_architecture_node(s, llm, settings))
    graph.add_node("data_architecture", lambda s: data_architecture_node(s, llm, settings))
    graph.add_node("cloud_infra", lambda s: cloud_infra_node(s, llm, settings))
    graph.add_node("security_architecture", lambda s: security_architecture_node(s, llm, settings))
    graph.add_node(
        "validate_architecture",
        (lambda s: validation_repair_loop_node(s, llm, settings)) if enable_repair_loop else validate_architecture_stage_node,
    )

    def ea_entry_router(
        state: ArchitectState,
    ) -> Literal["orchestrator", "business_architecture", "software_architecture"]:
        stage = state.get("checkpoint_stage", "")
        if stage == "layers_pending":
            return "software_architecture"
        if stage == "assumptions_resolved":
            return "business_architecture"
        return "orchestrator"

    def after_orchestrator_router(state: ArchitectState) -> Literal["business_architecture", "__end__"]:
        if state.get("checkpoint_stage") == "awaiting_assumptions_approval":
            return "__end__"
        return "business_architecture"

    def after_business_process_router(
        _state: ArchitectState,
    ) -> Literal["validate_business_process", "software_architecture"]:
        if stop_after == "business_and_process":
            return "validate_business_process"
        return "software_architecture"

    def after_data_arch_router(
        state: ArchitectState,
    ) -> Literal["cloud_infra", "validate_architecture"]:
        mode = state.get("pipeline_mode") or settings.pipeline_mode
        if mode == "mvp":
            return "validate_architecture"
        return "cloud_infra"

    graph.add_conditional_edges(
        START,
        ea_entry_router,
        {
            "orchestrator": "orchestrator",
            "business_architecture": "business_architecture",
            "software_architecture": "software_architecture",
        },
    )
    graph.add_conditional_edges(
        "orchestrator",
        after_orchestrator_router,
        {"business_architecture": "business_architecture", "__end__": END},
    )
    graph.add_edge("business_architecture", "business_process")
    graph.add_conditional_edges(
        "business_process",
        after_business_process_router,
        {
            "validate_business_process": "validate_business_process",
            "software_architecture": "software_architecture",
        },
    )
    graph.add_edge("validate_business_process", END)
    graph.add_edge("software_architecture", "data_architecture")
    graph.add_conditional_edges(
        "data_architecture",
        after_data_arch_router,
        {
            "cloud_infra": "cloud_infra",
            "validate_architecture": "validate_architecture",
        },
    )
    graph.add_edge("cloud_infra", "security_architecture")
    graph.add_edge("security_architecture", "validate_architecture")
    graph.add_edge("validate_architecture", END)
    return graph.compile()


def run_ea_orchestration(
    *,
    brief: str,
    industry_id: IndustryId = "ecommerce",
    profile_id: str = "apex_ecommerce",
    settings: StudioSettings,
    audience_mode: AudienceMode = "both",
    pipeline_mode: PipelineMode = "full",
    require_human_checkpoints: bool = True,
    on_node_update: Callable[[str, ArchitectState], None] | None = None,
) -> ArchitectState:
    """Run EA Orchestrator (pauses at `awaiting_assumptions_approval`, or continues to `layers_pending`)."""
    t0 = time.perf_counter()
    app = build_ea_graph(settings)
    init_state = create_ea_initial_state(
        brief=brief,
        industry_id=industry_id,
        profile_id=profile_id,
        settings=settings,
        audience_mode=audience_mode,
        pipeline_mode=pipeline_mode,
        require_human_checkpoints=require_human_checkpoints,
    )
    out: ArchitectState = _execute_graph(app, init_state, on_node_update=on_node_update)  # type: ignore[arg-type, assignment]
    if out.get("checkpoint_stage") != "awaiting_assumptions_approval":
        _persist_ea_run_telemetry(out, settings, time.perf_counter() - t0)
    return out


def resume_ea_after_assumptions(
    state: ArchitectState,
    *,
    answers: dict[str, str] | None = None,
    confirmed_assumption_ids: list[str] | None = None,
    edited_assumptions: dict[str, str] | None = None,
    rejected_assumption_ids: list[str] | None = None,
    settings: StudioSettings | None = None,
) -> ArchitectState:
    """Apply Checkpoint 1 human answers and assumption confirmations/edits/rejections, logging to audit trail."""
    resumed: ArchitectState = dict(state)  # type: ignore[assignment]
    ans_map = {k.strip(): v.strip() for k, v in (answers or {}).items() if v and v.strip()}
    confirmed_set = set(confirmed_assumption_ids or [])
    edited_map = {k: v.strip() for k, v in (edited_assumptions or {}).items() if v and v.strip()}
    rejected_set = set(rejected_assumption_ids or [])

    raw_questions = list(resumed.get("clarifying_questions") or [])
    recorded_answers = dict(resumed.get("user_answers") or {})
    open_questions: list[dict[str, Any]] = []
    for q in raw_questions:
        qid = str(q.get("question_id", ""))
        item_key = str(q.get("checklist_item", ""))
        matched_answer = ans_map.get(qid) or ans_map.get(item_key) or ""
        if matched_answer:
            recorded_answers[qid or item_key] = matched_answer
        else:
            open_questions.append({**q, "status": "unanswered"})

    model = ArchitectureModel.model_validate(resumed.get("architecture_model") or {})
    updated_assumptions = []
    for asm in model.assumptions:
        if asm.id in rejected_set:
            continue
        new_text = edited_map.get(asm.id, asm.text)
        is_confirmed = asm.confirmed_by_user or (asm.id in confirmed_set) or (asm.id in edited_map)
        updated_assumptions.append(
            asm.model_copy(
                update={
                    "text": new_text,
                    "confirmed_by_user": is_confirmed,
                    "output_label": "[CONFIRMED]" if is_confirmed else "[UNCONFIRMED]",
                    "labeled_in_output": not is_confirmed,
                }
            )
        )
    model = model.model_copy(update={"assumptions": updated_assumptions})

    logs = list(resumed.get("agent_logs") or [])
    logs.append(
        f"Human Checkpoint 1: {len(recorded_answers)} question(s) answered, "
        f"{len(open_questions)} open question(s) carried forward, "
        f"{sum(1 for a in updated_assumptions if a.confirmed_by_user)} assumption(s) confirmed, "
        f"{len(rejected_set)} rejected."
    )

    is_mock = (
        settings.use_demo_mode()
        if settings is not None
        else (resumed.get("orchestrator_plan") or {}).get("demo_mode_label") == "MOCK"
    )
    append_audit_entry(
        AuditEntry(
            run_id=resumed.get("run_id", "ea_run"),
            pack_id=resumed.get("industry_id", "ecommerce"),
            profile_id=resumed.get("profile_id", "apex_ecommerce"),
            actor="human_user",
            action="assumptions_checkpoint_resolved",
            details=(
                f"Confirmed={sorted(confirmed_set)}, Edited={sorted(edited_map)}, "
                f"Rejected={sorted(rejected_set)}, OpenQuestions={len(open_questions)}"
            ),
            mode="MOCK" if is_mock else "gemini",
        )
    )

    resumed["user_answers"] = recorded_answers
    resumed["open_questions"] = open_questions
    resumed["rejected_assumption_ids"] = sorted(rejected_set)
    resumed["assumptions_confirmed"] = any(a.confirmed_by_user for a in updated_assumptions) or not updated_assumptions
    resumed["architecture_model"] = model.model_dump()
    resumed["checkpoint_stage"] = "assumptions_resolved"
    resumed["agent_logs"] = logs
    return resumed


def run_ea_business_and_process(
    state: ArchitectState,
    *,
    settings: StudioSettings,
    on_node_update: Callable[[str, ArchitectState], None] | None = None,
) -> ArchitectState:
    """Resume EA graph from Checkpoint 1 through Business Arch, Business Process, and stage validators."""
    t0 = time.perf_counter()
    resumed: ArchitectState = dict(state)  # type: ignore[assignment]
    if resumed.get("checkpoint_stage") != "assumptions_resolved":
        resumed = resume_ea_after_assumptions(resumed, settings=settings)
    app = build_ea_graph(settings, stop_after="business_and_process")
    out: ArchitectState = _execute_graph(app, resumed, on_node_update=on_node_update)  # type: ignore[arg-type, assignment]
    _persist_ea_run_telemetry(out, settings, time.perf_counter() - t0)
    return out


def run_ea_layers(
    state: ArchitectState,
    *,
    settings: StudioSettings,
    pipeline_mode: PipelineMode | None = None,
    enable_repair_loop: bool = False,
    on_node_update: Callable[[str, ArchitectState], None] | None = None,
) -> ArchitectState:
    """Run EA graph from Checkpoint 1 (or `layers_pending`) through all enabled layers and validation/repair."""
    t0 = time.perf_counter()
    resumed: ArchitectState = dict(state)  # type: ignore[assignment]
    if pipeline_mode is not None:
        resumed["pipeline_mode"] = pipeline_mode
    if resumed.get("checkpoint_stage") not in {"assumptions_resolved", "layers_pending"}:
        resumed = resume_ea_after_assumptions(resumed, settings=settings)
    app = build_ea_graph(settings, stop_after="layers", enable_repair_loop=enable_repair_loop)
    out: ArchitectState = _execute_graph(app, resumed, on_node_update=on_node_update)  # type: ignore[arg-type, assignment]
    _persist_ea_run_telemetry(out, settings, time.perf_counter() - t0)
    return out


def run_ea_validation_and_repair(
    state: ArchitectState,
    *,
    settings: StudioSettings,
    llm_client: StudioLLMClient | None = None,
) -> ArchitectState:
    """Execute deterministic validation + targeted upstream-first repair loop on an existing ArchitectState."""
    t0 = time.perf_counter()
    llm = llm_client or StudioLLMClient(settings)
    working: ArchitectState = dict(state)  # type: ignore[assignment]
    delta = validation_repair_loop_node(working, llm, settings)
    working.update(delta)  # type: ignore[typeddict-item]
    _persist_ea_run_telemetry(working, settings, time.perf_counter() - t0)
    return working


def run_ea_review_loop(
    state: ArchitectState,
    *,
    settings: StudioSettings,
    llm_client: StudioLLMClient | None = None,
) -> ArchitectState:
    """Execute Architecture Review agent + bounded revision/repair loop + validator gate (Milestone 5)."""
    t0 = time.perf_counter()
    llm = llm_client or StudioLLMClient(settings)
    working: ArchitectState = dict(state)  # type: ignore[assignment]
    updated = review_revision_loop_node(working, llm, settings)
    _persist_ea_run_telemetry(updated, settings, time.perf_counter() - t0)
    return updated


def run_ea_export(
    state: ArchitectState,
    *,
    export_kind: Literal["auto", "draft", "final"] = "auto",
    output_dir: Path | None = None,
    audience_mode: AudienceMode | None = None,
    settings: StudioSettings | None = None,
) -> ArchitectState:
    """Export final approved blueprint bundle (or DRAFT watermarked bundle, refusing rejected runs)."""
    cfg = settings or StudioSettings(demo_mode=True)
    working: ArchitectState = dict(state)  # type: ignore[assignment]
    export_result = export_ea_bundle(
        working,
        export_kind=export_kind,
        output_dir=output_dir,
        audience_mode=audience_mode,
        settings=cfg,
    )
    logs = list(working.get("agent_logs") or [])
    logs.append(f"Report Exporter: Exported {export_result['zip_path']}.")
    working["exporter_output"] = export_result
    working["agent_logs"] = logs
    return working


__all__ = [
    "build_ea_graph",
    "build_studio_graph",
    "create_ea_initial_state",
    "create_initial_state",
    "resolve_ea_final_checkpoint",
    "resume_ea_after_assumptions",
    "run_core_ideation",
    "run_core_production",
    "run_ea_business_and_process",
    "run_ea_export",
    "run_ea_layers",
    "run_ea_orchestration",
    "run_ea_review_loop",
    "run_ea_validation_and_repair",
    "should_revise",
]
