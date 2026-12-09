"""Enterprise Architect AI report renderer, traceability CSV, JSON round-trip check, and ZIP exporter."""

from __future__ import annotations

import csv
import html
import io
import json
import re
import zipfile
from pathlib import Path
from typing import Any, Literal

from studio.config import RUNS_DIR, StudioSettings, ensure_data_dirs
from studio.ea.diagrams import render_deployment_diagram, render_er_diagram, render_process_flowchart
from studio.ea.schemas import (
    ArchReviewReport,
    ArchitectState,
    ArchitectureModel,
    AudienceMode,
    ValidationIssue,
    ValidationReport,
    ValidationStage,
)
from studio.ea.validators import (
    build_traceability_matrix,
    compute_security_checklist_coverage,
    load_security_checklist,
    validate_architecture_model,
    validate_mermaid_structure,
)
from studio.schemas import utc_now_iso

_MD_LINK_START_RE = re.compile(r"(!?)\[")


def escape_md_text(value: Any) -> str:
    """Escape HTML, backticks, pipes, newlines, and link syntax in model-derived Markdown text."""
    text = str(value if value is not None else "")
    text = text.replace("\r\n", " ").replace("\n", " ").replace("\r", " ").replace("\t", " ")
    text = html.escape(text, quote=True)
    text = text.replace("`", "\\`")
    text = text.replace("|", "\\|")
    text = _MD_LINK_START_RE.sub(lambda m: ("\\!\\[" if m.group(1) else "\\["), text)
    text = text.replace("]", "\\]")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def format_cell_with_ellipsis(value: Any, max_len: int | None = None) -> str:
    """Escape Markdown table cell text without silent truncation; if shortened, end with '...'."""
    escaped = escape_md_text(value)
    if max_len is not None and len(escaped) > max_len and max_len >= 4:
        return escaped[: max_len - 3].rstrip() + "..."
    return escaped


def _detect_is_mock(state: ArchitectState, settings: StudioSettings | None = None) -> bool:
    if settings is not None and settings.use_demo_mode():
        return True
    if (state.get("orchestrator_plan") or {}).get("demo_mode_label") == "MOCK":
        return True
    if (state.get("review_result") or {}).get("demo_mode_label") == "MOCK":
        return True
    for item in state.get("agent_telemetry") or []:
        if item.get("mode") == "mock":
            return True
    return False


def _validate_and_render_diagram_block(
    *,
    diagram_name: str,
    diagram_text: str,
) -> tuple[str, bool, str]:
    """Return `(markdown_block, is_valid, cleaned_mmd_text)` for a diagram."""
    if not diagram_text.strip():
        return "_None (no diagram generated)._", False, ""
    res = validate_mermaid_structure(diagram_text, diagram_name=diagram_name, use_cli_if_available=False)
    if not res.valid:
        err = escape_md_text("; ".join(res.errors))
        block = f"> **Diagram structural validation error (`{escape_md_text(diagram_name)}`):** {err} — diagram omitted."
        return block, False, ""
    cleaned = diagram_text.strip()
    return f"```mermaid\n{cleaned}\n```", True, cleaned


def _format_table(headers: list[str], rows: list[list[str]]) -> list[str]:
    if not rows:
        return ["_None._"]
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(row) + " |")
    return lines


def render_architecture_blueprint_markdown(
    state: ArchitectState,
    *,
    audience_mode: AudienceMode | None = None,
    settings: StudioSettings | None = None,
    run_timestamp_utc: str | None = None,
) -> tuple[str, dict[str, str], ValidationReport, ArchReviewReport]:
    """Deterministically render the full Enterprise Architecture Markdown blueprint from typed state."""
    cfg = settings or StudioSettings(demo_mode=True)
    aud_mode: AudienceMode = audience_mode or state.get("audience_mode") or "both"  # type: ignore[assignment]
    pipeline_mode = str(state.get("pipeline_mode") or cfg.pipeline_mode or "full")
    val_stage: ValidationStage = "mvp" if pipeline_mode == "mvp" else "full"
    is_mock = _detect_is_mock(state, cfg)

    model = ArchitectureModel.model_validate(state.get("architecture_model") or {})
    extra_issues = [ValidationIssue.model_validate(i) for i in (state.get("pending_diagram_issues") or [])]

    # Always compute fresh deterministic validation & traceability over the model
    if state.get("validation_report"):
        val_report = ValidationReport.model_validate(state["validation_report"])
    else:
        val_report = validate_architecture_model(model, stage=val_stage, use_mermaid_cli=False, extra_issues=extra_issues)

    rev_report = ArchReviewReport.model_validate(state.get("review_result") or {})
    approval_rec = state.get("final_approval_record") or {}
    checkpoint_stage = str(state.get("checkpoint_stage", ""))
    is_approved = (
        checkpoint_stage == "completed"
        and bool(state.get("ready_for_export"))
        and approval_rec.get("decision") == "approve"
    )
    approved_with_open = bool(approval_rec.get("approved_with_known_open_issues")) or bool(
        state.get("open_issues_banner")
    )

    run_id = escape_md_text(state.get("run_id") or "ea_run")
    run_date = escape_md_text(run_timestamp_utc or utc_now_iso())
    gen_model = "MOCK (offline fixture)" if is_mock else escape_md_text(cfg.gemini_model)
    rev_model = (
        f"MOCK (simulated {cfg.reviewer_model or cfg.gemini_model})"
        if is_mock
        else escape_md_text(rev_report.model_used or cfg.reviewer_model or cfg.gemini_model)
    )
    same_model_flag = bool(state.get("same_model_review") or rev_report.same_model_review)
    same_model_str = "Yes — same-model review" if same_model_flag else "No"

    lines: list[str] = []
    # Watermarks (MOCK + DRAFT, NOT APPROVED)
    if is_mock:
        lines.append("> **WATERMARK: MOCK, generated with offline fixtures** — Not live LLM output or production benchmarks.")
    if not is_approved:
        lines.append("> **WATERMARK: DRAFT, NOT APPROVED** — Checkpoint 2 approval has not been granted.")
    if is_mock or not is_approved:
        lines.append("")

    # 1. Header
    project_name = escape_md_text(model.company_name or state.get("profile_id") or "Enterprise Architecture Blueprint")
    lines.extend(
        [
            f"# Enterprise Architecture Blueprint: {project_name}",
            "",
            f"- **Run ID:** `{run_id}` | **Run Date (UTC):** `{run_date}`",
            f"- **Run Mode:** `{'MOCK (offline fixtures)' if is_mock else 'LIVE'}` | **Pipeline Mode:** `{escape_md_text(pipeline_mode)}` | **Audience Mode:** `{escape_md_text(aud_mode)}`",
            f"- **Generator Model:** `{gen_model}` | **Reviewer Model:** `{rev_model}` | **Same-Model Review:** `{same_model_str}`",
            "",
        ]
    )

    # 2. Status Banner & Open Issues Banner
    val_status = "PASSED" if val_report.passed else "OPEN ISSUES"
    rev_status = (
        f"{rev_report.overall_score:.2f}/10 (gate_passed={rev_report.gate_passed}, model judgment, not validation)"
        if rev_report.sub_scores
        else "Not run yet (model judgment, not validation)"
    )
    if is_approved and approved_with_open:
        cp2_status = "APPROVED WITH KNOWN OPEN ISSUES"
    elif is_approved:
        cp2_status = "APPROVED"
    elif checkpoint_stage == "rejected":
        cp2_status = "REJECTED"
    else:
        cp2_status = f"DRAFT, NOT APPROVED (`{escape_md_text(checkpoint_stage or 'pending')}`)"

    lines.extend(
        [
            "## Status Summary",
            "",
            f"- **Deterministic Validation:** `{val_status}` (`stage={escape_md_text(val_report.stage)}`, `requirement_coverage={val_report.requirement_coverage:.0%}`, `cross_layer_consistency={val_report.cross_layer_consistency:.0%}`)",
            f"- **Architecture Review:** {rev_status}",
            f"- **Checkpoint 2 Decision:** `{cp2_status}`",
            f"- **Needs-Verification Items:** `{model.needs_verification_count}`",
            "",
        ]
    )

    unconfirmed_asms = [a for a in model.assumptions if not a.confirmed_by_user]
    open_qs = list(state.get("open_questions") or [])
    has_open = (
        bool(val_report.issues)
        or bool(rev_report.issues)
        or approved_with_open
        or bool(unconfirmed_asms)
        or bool(open_qs)
    )
    if has_open:
        lines.append("> **OPEN ISSUES BANNER:** Unresolved items require attention before relying on this blueprint.")
        lines.append(">")
        for iss in val_report.issues:
            eids = ", ".join(escape_md_text(e) for e in iss.element_ids) or "none"
            lines.append(
                f"> - `[Validator / {escape_md_text(iss.responsible_layer)}]` ({eids}) {escape_md_text(iss.message)}"
            )
        for r_iss in rev_report.issues:
            eids = ", ".join(escape_md_text(e) for e in r_iss.element_ids) or "none"
            lines.append(
                f"> - `[Review / {escape_md_text(r_iss.responsible_layer)}]` ({eids}) {escape_md_text(r_iss.instruction)}"
            )
        for asm in unconfirmed_asms:
            lines.append(
                f"> - `[Orchestrator / Unconfirmed Assumption]` ({escape_md_text(asm.id)}) {escape_md_text(asm.text)}"
            )
        for oq in open_qs:
            lines.append(
                f"> - `[Orchestrator / Unanswered Question]` ({escape_md_text(oq.get('question_id', 'Q'))}) {escape_md_text(oq.get('question', ''))}"
            )
        if approved_with_open and not val_report.issues and not rev_report.issues and not unconfirmed_asms and not open_qs:
            lines.append("> - Approved explicitly with known open issues recorded at Checkpoint 2.")
        lines.append("")

    # Audience-mode Executive Summary framing (same underlying model facts across all 3 modes)
    if aud_mode in {"business_owner", "both"}:
        lines.extend(
            [
                "## Executive Overview",
                "",
                escape_md_text(
                    model.executive_summary
                    or (
                        f"{model.company_name or 'This organization'} ({model.industry}) maps "
                        f"{len(model.requirements)} requirements across {len(model.capabilities)} business capabilities, "
                        f"{len(model.processes)} workflows, {len(model.applications)} applications, "
                        f"{len(model.data_entities)} data entities, {len(model.infrastructure_components)} infrastructure nodes, "
                        f"and {len(model.security_controls)} security controls using recommended style `{model.recommended_style}`."
                    )
                ),
                "",
            ]
        )

    # 3. Requirements & Assumptions
    lines.extend(["## Requirements & Assumptions", ""])
    lines.append("### Requirements")
    lines.extend(
        _format_table(
            ["ID", "Type", "Source", "Requirement", "Needs Verification"]
            if aud_mode != "business_owner"
            else ["ID", "Type", "Summary"],
            [
                [
                    escape_md_text(r.id),
                    escape_md_text(r.req_type),
                    escape_md_text(r.source),
                    escape_md_text(r.text),
                    "Yes" if r.needs_verification else "No",
                ]
                if aud_mode != "business_owner"
                else [escape_md_text(r.id), escape_md_text(r.req_type), f"{escape_md_text(r.text)} (source={escape_md_text(r.source)}, verify={r.needs_verification})"]
                for r in model.requirements
            ],
        )
    )
    lines.extend(["", "### Assumptions"])
    if model.assumptions:
        for asm in model.assumptions:
            status_lbl = "CONFIRMED" if asm.confirmed_by_user else "UNCONFIRMED"
            rat = f" — Rationale: {escape_md_text(asm.rationale)}" if asm.rationale else ""
            lines.append(f"- `{escape_md_text(asm.id)}` **[{status_lbl}]** {escape_md_text(asm.text)}{rat}")
    else:
        lines.append("_None._")
    lines.extend(["", "### Unanswered Clarifying Questions"])
    if open_qs:
        for oq in open_qs:
            lines.append(
                f"- `{escape_md_text(oq.get('question_id', ''))}` ({escape_md_text(oq.get('checklist_item', ''))}): {escape_md_text(oq.get('question', ''))}"
            )
    else:
        lines.append("_None._")
    lines.append("")

    # 4. Business Architecture
    lines.extend(["## Business Architecture", ""])
    lines.append("### Departments")
    if model.departments:
        for dept in model.departments:
            lines.append(f"- **{escape_md_text(dept.name)}:** {escape_md_text(dept.responsibilities)}")
    else:
        lines.append("_None defined._")
    lines.extend(["", "### Capabilities"])
    lines.extend(
        _format_table(
            ["ID", "Capability", "Owning Dept", "Requirements", "Manual"]
            if aud_mode != "business_owner"
            else ["Capability", "Department & Coverage"],
            [
                [
                    escape_md_text(c.id),
                    escape_md_text(c.name),
                    escape_md_text(c.owning_department),
                    escape_md_text(", ".join(c.requirement_ids) or "none"),
                    "Yes" if c.manual else "No",
                ]
                if aud_mode != "business_owner"
                else [
                    f"{escape_md_text(c.id)}: {escape_md_text(c.name)}",
                    f"Dept: {escape_md_text(c.owning_department)} | Reqs: {escape_md_text(', '.join(c.requirement_ids) or 'none')} | Manual: {c.manual}",
                ]
                for c in model.capabilities
            ],
        )
    )
    lines.append("")

    # 5. Business Processes & Diagrams
    collected_diagrams: dict[str, str] = {}
    lines.extend(["## Business Processes", ""])
    if not model.processes:
        lines.append("_None._\n")
    else:
        for proc in model.processes:
            pname = escape_md_text(proc.name or proc.id)
            caps_str = escape_md_text(", ".join(proc.capability_ids) or "none")
            lines.append(f"### `{escape_md_text(proc.id)}` — {pname} (Capabilities: {caps_str})")
            lines.append("")
            raw_flow = proc.mermaid_diagram.strip() or (render_process_flowchart(proc) if proc.structured_steps else "")
            dname = f"process_{proc.id}"
            block_md, is_valid_diag, clean_mmd = _validate_and_render_diagram_block(
                diagram_name=dname,
                diagram_text=raw_flow,
            )
            lines.append(block_md)
            if is_valid_diag:
                collected_diagrams[f"{dname}.mmd"] = clean_mmd
            lines.append("")
            lines.append("**Bottleneck Hypotheses:**")
            if proc.bottleneck_hypotheses:
                for bh in proc.bottleneck_hypotheses:
                    sids = escape_md_text(", ".join(bh.step_ids) or "none")
                    lines.append(
                        f"- `{escape_md_text(bh.hypothesis_id or 'BH')}` (Steps: {sids}) "
                        f"**[{escape_md_text(bh.status_label)}]** {escape_md_text(bh.description)}"
                    )
            elif proc.bottlenecks:
                for b in proc.bottlenecks:
                    lines.append(f"- **[hypothesis, needs verification]** {escape_md_text(b)}")
            else:
                lines.append("_None identified._")
            lines.append("")

    # 6. Application Architecture
    lines.extend(["## Application Architecture", ""])
    lines.append(f"- **Recommended Style:** `{escape_md_text(model.recommended_style)}`")
    lines.append(
        f"- **Driving Requirements:** {escape_md_text(', '.join(model.style_driving_requirement_ids) or 'none')}"
    )
    if model.style_tradeoffs:
        lines.append("- **Trade-offs:**")
        for tr in model.style_tradeoffs:
            lines.append(f"  - {escape_md_text(tr)}")
    lines.extend(["", "### Applications"])
    lines.extend(
        _format_table(
            ["ID", "Application", "Department", "Capabilities", "Vendor (Example)", "Needs Verification"]
            if aud_mode != "business_owner"
            else ["Application", "Purpose & Owner"],
            [
                [
                    escape_md_text(a.id),
                    f"{escape_md_text(a.name or a.id)} — {escape_md_text(a.purpose)}",
                    escape_md_text(a.owning_department),
                    escape_md_text(", ".join(a.capability_ids) or "none"),
                    escape_md_text(a.vendor or "none"),
                    "Yes" if a.needs_verification else "No",
                ]
                if aud_mode != "business_owner"
                else [
                    f"{escape_md_text(a.id)}: {escape_md_text(a.name or a.id)}",
                    f"{escape_md_text(a.purpose)} (Dept: {escape_md_text(a.owning_department)}; Caps: {escape_md_text(', '.join(a.capability_ids) or 'none')}; Vendor: {escape_md_text(a.vendor or 'none')}; Verify: {a.needs_verification})",
                ]
                for a in model.applications
            ],
        )
    )
    lines.extend(["", "### Integrations"])
    lines.extend(
        _format_table(
            ["ID", "Source", "Target", "Protocol", "Data Exchanged"]
            if aud_mode != "business_owner"
            else ["Integration", "Flow"],
            [
                [
                    escape_md_text(i.id),
                    escape_md_text(i.source_application_id),
                    escape_md_text(i.target_application_id),
                    escape_md_text(i.protocol),
                    escape_md_text(i.data_exchanged),
                ]
                if aud_mode != "business_owner"
                else [
                    escape_md_text(i.id),
                    f"{escape_md_text(i.source_application_id)} -> {escape_md_text(i.target_application_id)} via {escape_md_text(i.protocol)} ({escape_md_text(i.data_exchanged)})",
                ]
                for i in model.integrations
            ],
        )
    )
    lines.append("")

    # 7. Data Architecture
    lines.extend(["## Data Architecture", ""])
    lines.extend(["### Data Entities"])
    lines.extend(
        _format_table(
            ["ID", "Entity", "Owning App", "Sensitivity", "Attributes"]
            if aud_mode != "business_owner"
            else ["Data Entity", "Owner & Sensitivity"],
            [
                [
                    escape_md_text(d.id),
                    escape_md_text(d.name or d.id),
                    escape_md_text(", ".join(d.effective_owners()) or "none"),
                    escape_md_text(d.sensitivity_level),
                    escape_md_text(", ".join(d.attributes) or "none"),
                ]
                if aud_mode != "business_owner"
                else [
                    f"{escape_md_text(d.id)}: {escape_md_text(d.name or d.id)}",
                    f"Owner: {escape_md_text(', '.join(d.effective_owners()) or 'none')} | Sensitivity: {escape_md_text(d.sensitivity_level)} | Fields: {escape_md_text(', '.join(d.attributes) or 'none')}",
                ]
                for d in model.data_entities
            ],
        )
    )
    lines.extend(["", "### Storage Choices"])
    if model.storage_choices:
        for sc in model.storage_choices:
            lines.append(
                f"- **{escape_md_text(sc.entity_group)}** (`{escape_md_text(sc.storage_type)}`, entities: {escape_md_text(', '.join(sc.entity_ids) or 'none')}): {escape_md_text(sc.rationale)}"
            )
    else:
        lines.append("_None._")
    lines.extend(["", "### Entity-Relationship Diagram"])
    er_raw = model.data_er_diagram.strip() or render_er_diagram(model.data_entities, model.entity_relationships)
    er_md, er_ok, er_clean = _validate_and_render_diagram_block(diagram_name="data_er_diagram", diagram_text=er_raw)
    lines.append(er_md)
    if er_ok:
        collected_diagrams["data_er_diagram.mmd"] = er_clean
    lines.append("")

    # 8. Cloud & Infrastructure Architecture
    lines.extend(["## Cloud and Infrastructure Architecture", ""])
    if pipeline_mode == "mvp" and not model.infrastructure_components:
        lines.append("_Layer skipped (`PIPELINE_MODE=mvp`)._")
    else:
        if model.scalability_notes:
            lines.append(f"- **Scalability & Resilience Overview:** {escape_md_text(model.scalability_notes)}")
            lines.append("")
        lines.extend(
            _format_table(
                ["ID", "Component", "Type", "Hosted Apps", "Resilience Notes"]
                if aud_mode != "business_owner"
                else ["Infrastructure", "Hosts & Resilience"],
                [
                    [
                        escape_md_text(inf.id),
                        escape_md_text(inf.name or inf.id),
                        escape_md_text(inf.component_type),
                        escape_md_text(", ".join(inf.hosted_application_ids) or "none"),
                        escape_md_text(inf.resilience_notes or "none"),
                    ]
                    if aud_mode != "business_owner"
                    else [
                        f"{escape_md_text(inf.id)}: {escape_md_text(inf.name or inf.id)} ({escape_md_text(inf.component_type)})",
                        f"Apps: {escape_md_text(', '.join(inf.hosted_application_ids) or 'none')} | {escape_md_text(inf.resilience_notes or 'none')}",
                    ]
                    for inf in model.infrastructure_components
                ],
            )
        )
        lines.extend(["", "### Deployment Diagram"])
        dep_raw = model.deployment_diagram.strip() or render_deployment_diagram(
            model.infrastructure_components, model.applications, model.integrations
        )
        dep_md, dep_ok, dep_clean = _validate_and_render_diagram_block(
            diagram_name="deployment_diagram", diagram_text=dep_raw
        )
        lines.append(dep_md)
        if dep_ok:
            collected_diagrams["deployment_diagram.mmd"] = dep_clean
    lines.append("")

    # 9. Security Architecture
    lines.extend(["## Security Architecture", ""])
    checklist_meta = load_security_checklist()
    sec_cov, missing_sec, sec_notice = compute_security_checklist_coverage(model, industry=model.industry)
    if pipeline_mode == "mvp" and not model.security_controls and not model.risks:
        lines.append("_Layer skipped (`PIPELINE_MODE=mvp`)._")
    else:
        lines.append(
            f"- **Baseline Security Checklist Coverage:** `{sec_cov:.0%}` "
            f"(Checklist version `{escape_md_text(checklist_meta.get('version', '1.0.0'))}` — **{escape_md_text(sec_notice)}**)"
        )
        if missing_sec:
            lines.append(
                f"- **Uncovered Baseline Items:** {escape_md_text(', '.join(missing_sec))}"
            )
        lines.extend(["", "### Security Controls"])
        lines.extend(
            _format_table(
                ["ID", "Control", "Protected Assets", "Threat Addressed"],
                [
                    [
                        escape_md_text(s.id),
                        escape_md_text(s.name or s.id),
                        escape_md_text(", ".join(s.protects_asset_ids) or "none"),
                        escape_md_text(s.threat_addressed),
                    ]
                    for s in model.security_controls
                ],
            )
        )
        lines.extend(["", "### Risk Register"])
        lines.extend(
            _format_table(
                ["ID", "Severity", "Risk Description", "Mitigation", "Owner", "Label"],
                [
                    [
                        escape_md_text(rk.id),
                        escape_md_text(rk.severity),
                        escape_md_text(rk.description),
                        escape_md_text(rk.mitigation),
                        escape_md_text(rk.owner),
                        escape_md_text(rk.assessment_label),
                    ]
                    for rk in model.risks
                ],
            )
        )
    lines.append("")

    # 10. Architecture Review (kept strictly separate from deterministic metrics)
    lines.extend(
        [
            "## Architecture Review",
            "",
            "> **Label:** `model judgment, not validation` — kept separate from deterministic validator metrics.",
            "",
        ]
    )
    if rev_report.sub_scores:
        lines.append(
            f"- **Overall Review Score (code-computed mean):** `{rev_report.overall_score:.2f}/10` | **Gate Passed:** `{rev_report.gate_passed}`"
        )
        if rev_report.same_model_review:
            lines.append(f"- **Reviewer Notice:** `{escape_md_text(rev_report.same_model_notice or 'same-model review')}`")
        if rev_report.review_quality_flags:
            lines.append(
                f"- **Review Quality Flags:** {escape_md_text('; '.join(rev_report.review_quality_flags))}"
            )
        lines.append("")
        lines.extend(
            _format_table(
                ["Criterion", "Score (/10)", "Reason", "Cited IDs"],
                [
                    [
                        escape_md_text(k.replace("_", " ").title()),
                        str(v.score),
                        escape_md_text(v.reason),
                        escape_md_text(", ".join(v.cited_ids) or "none"),
                    ]
                    for k, v in rev_report.sub_scores.items()
                ],
            )
        )
        lines.extend(["", "### Review Issues"])
        if rev_report.issues:
            for r_iss in rev_report.issues:
                lines.append(
                    f"- `[{escape_md_text(r_iss.severity)} / {escape_md_text(r_iss.responsible_layer)}]` ({escape_md_text(', '.join(r_iss.element_ids))}) {escape_md_text(r_iss.instruction)}"
                )
        else:
            lines.append("_None._")
    else:
        lines.append("_Architecture review not executed yet._")
    lines.append("")

    # 11. Traceability Matrix
    trace_rows, req_cov = build_traceability_matrix(model)
    lines.extend(
        [
            "## Traceability Matrix",
            "",
            f"- **Deterministic Requirement Coverage:** `{req_cov:.0%}`",
            "",
        ]
    )
    trace_table_rows: list[list[str]] = []
    for row in trace_rows:
        has_downstream = bool(row.application_ids or row.security_control_ids)
        status_str = "LINKED" if (row.satisfied and has_downstream) else "**HIGHLIGHT: NO DOWNSTREAM LINK**"
        trace_table_rows.append(
            [
                escape_md_text(row.requirement_id),
                escape_md_text(", ".join(row.capability_ids) or "none"),
                escape_md_text(", ".join(row.application_ids) or "none"),
                escape_md_text(", ".join(row.data_entity_ids) or "none"),
                escape_md_text(", ".join(row.infrastructure_ids) or "none"),
                escape_md_text(", ".join(row.security_control_ids) or "none"),
                status_str,
            ]
        )
    lines.extend(
        _format_table(
            ["Requirement", "Capabilities", "Applications", "Data Entities", "Infrastructure", "Security Controls", "Status"],
            trace_table_rows,
        )
    )
    lines.append("")

    # 12. Needs-Verification Register
    lines.extend(["## Needs-Verification Register", ""])
    flagged_rows: list[list[str]] = []
    for _lyr, elem in model.all_elements():
        if elem.needs_verification:
            flagged_rows.append(
                [
                    escape_md_text(type(elem).__name__),
                    escape_md_text(elem.id),
                    escape_md_text(elem.source_ref or "No source_ref supplied"),
                ]
            )
    lines.extend(_format_table(["Element Type", "Element ID", "Source Ref / Note"], flagged_rows))
    lines.append("")

    # 13. Appendix (Telemetry from this run only + repair & review history)
    lines.extend(["## Appendix: Run Telemetry & History", ""])
    telemetry = list(state.get("agent_telemetry") or [])
    if telemetry:
        lines.extend(
            _format_table(
                ["Agent", "Model", "Round", "Tokens", "Cost (USD)", "Latency (ms)"],
                [
                    [
                        escape_md_text(t.get("agent", "")),
                        escape_md_text(t.get("model", "")),
                        str(int(t.get("round_number", 1))),
                        str(int(t.get("tokens", 0))),
                        f"${float(t.get('estimated_cost_usd', 0.0)):.5f}",
                        f"{float(t.get('latency_ms', 0.0)):.1f}",
                    ]
                    for t in telemetry
                ],
            )
        )
    else:
        lines.append("_No per-agent telemetry recorded in this state._")

    rep_hist = list(state.get("repair_history") or [])
    rev_hist = list(state.get("review_history") or [])
    lines.extend(["", f"- **Validation Repair Rounds Recorded:** `{len(rep_hist)}`"])
    for rh in rep_hist:
        lines.append(
            f"  - Round {rh.get('round_number')}: issues {rh.get('issues_before')} -> {rh.get('issues_after')}, layers={escape_md_text(rh.get('layers_repaired', []))}"
        )
    lines.extend([f"- **Review Loop Rounds Recorded:** `{len(rev_hist)}`"])
    for rvh in rev_hist:
        lines.append(
            f"  - Round {rvh.get('round_number')}: score={rvh.get('overall_score')}, issues {rvh.get('issues_before')} -> {rvh.get('issues_after')}, gate_passed={rvh.get('gate_passed')}"
        )
    lines.append("")

    return "\n".join(lines), collected_diagrams, val_report, rev_report


def _build_traceability_csv(model: ArchitectureModel) -> str:
    rows, _cov = build_traceability_matrix(model)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "requirement_id",
            "req_type",
            "satisfied",
            "has_downstream_link",
            "capability_ids",
            "application_ids",
            "data_entity_ids",
            "infrastructure_ids",
            "security_control_ids",
        ]
    )
    for r in rows:
        has_down = bool(r.application_ids or r.security_control_ids)
        writer.writerow(
            [
                r.requirement_id,
                r.req_type,
                str(r.satisfied),
                str(has_down),
                ";".join(r.capability_ids),
                ";".join(r.application_ids),
                ";".join(r.data_entity_ids),
                ";".join(r.infrastructure_ids),
                ";".join(r.security_control_ids),
            ]
        )
    return buf.getvalue()


def export_ea_bundle(
    state: ArchitectState,
    *,
    export_kind: Literal["auto", "draft", "final"] = "auto",
    output_dir: Path | None = None,
    audience_mode: AudienceMode | None = None,
    settings: StudioSettings | None = None,
) -> dict[str, Any]:
    """Export complete EA blueprint bundle (ZIP + artifacts) with approval gating & JSON round-trip check."""
    cfg = settings or StudioSettings(demo_mode=True)
    checkpoint_stage = str(state.get("checkpoint_stage", ""))
    approval_rec = state.get("final_approval_record") or {}
    if checkpoint_stage == "rejected" or approval_rec.get("decision") == "reject":
        raise PermissionError("Export refused: blueprint run was rejected at Checkpoint 2.")

    is_approved = (
        checkpoint_stage == "completed"
        and bool(state.get("ready_for_export"))
        and approval_rec.get("decision") == "approve"
    )
    if export_kind == "final" and not is_approved:
        raise PermissionError(
            "Final export refused without an explicit Checkpoint 2 'approve' decision."
        )

    is_draft = not is_approved
    is_mock = _detect_is_mock(state, cfg)
    prefix = f"{'MOCK_' if is_mock else ''}{'DRAFT_NOT_APPROVED_' if is_draft else ''}"

    ensure_data_dirs()
    run_id = state.get("run_id") or "ea_run"
    target_dir = output_dir or (RUNS_DIR / f"ea_{run_id}")
    target_dir.mkdir(parents=True, exist_ok=True)
    diag_dir = target_dir / "diagrams"
    diag_dir.mkdir(parents=True, exist_ok=True)

    run_ts = utc_now_iso()
    blueprint_md, diagrams_map, val_report, rev_report = render_architecture_blueprint_markdown(
        state,
        audience_mode=audience_mode,
        settings=cfg,
        run_timestamp_utc=run_ts,
    )

    model = ArchitectureModel.model_validate(state.get("architecture_model") or {})
    pipeline_mode = str(state.get("pipeline_mode") or cfg.pipeline_mode or "full")
    val_stage: ValidationStage = "mvp" if pipeline_mode == "mvp" else "full"
    extra_issues = [ValidationIssue.model_validate(i) for i in (state.get("pending_diagram_issues") or [])]

    # File names carry MOCK / DRAFT_NOT_APPROVED watermarks when applicable
    blueprint_name = f"{prefix}blueprint.md"
    model_json_name = f"{prefix}architecture_model.json"
    trace_csv_name = f"{prefix}traceability.csv"
    val_rev_name = f"{prefix}validation_and_review.json"
    meta_name = f"{prefix}run_metadata.json"
    readme_name = "README.txt"
    zip_name = f"{prefix}{run_id}_bundle.zip"

    blueprint_path = target_dir / blueprint_name
    model_json_path = target_dir / model_json_name
    trace_csv_path = target_dir / trace_csv_name
    val_rev_path = target_dir / val_rev_name
    meta_path = target_dir / meta_name
    readme_path = target_dir / readme_name
    zip_path = target_dir / zip_name

    blueprint_path.write_text(blueprint_md, encoding="utf-8")
    model_json_path.write_text(model.model_dump_json(indent=2), encoding="utf-8")

    # Code-side JSON round-trip verification against fresh validation of the serialized model
    baseline_report = validate_architecture_model(
        model,
        stage=val_stage,
        use_mermaid_cli=False,
        extra_issues=extra_issues,
    )
    reloaded_model = ArchitectureModel.model_validate_json(model_json_path.read_text(encoding="utf-8"))
    reloaded_report = validate_architecture_model(
        reloaded_model,
        stage=val_stage,
        use_mermaid_cli=False,
        extra_issues=extra_issues,
    )
    roundtrip_matches = (
        reloaded_report.passed == baseline_report.passed
        and reloaded_report.requirement_coverage == baseline_report.requirement_coverage
        and [i.model_dump() for i in reloaded_report.issues] == [i.model_dump() for i in baseline_report.issues]
    )
    if not roundtrip_matches:
        raise ValueError("JSON round-trip check failed: reloaded architecture_model.json produced different validation results.")

    trace_csv_path.write_text(_build_traceability_csv(model), encoding="utf-8")
    val_rev_path.write_text(
        json.dumps(
            {
                "validation_report": val_report.model_dump(),
                "review_result": rev_report.model_dump(),
                "checkpoint_2": approval_rec,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    mmd_rel_paths: list[str] = []
    for fname, content in sorted(diagrams_map.items()):
        mmd_name = f"{prefix}{fname}"
        mmd_path = diag_dir / mmd_name
        mmd_path.write_text(content + "\n", encoding="utf-8")
        mmd_rel_paths.append(f"diagrams/{mmd_name}")

    metadata = {
        "run_id": run_id,
        "exported_at_utc": run_ts,
        "mode": "MOCK" if is_mock else "LIVE",
        "watermark": "MOCK, generated with offline fixtures" if is_mock else ("DRAFT, NOT APPROVED" if is_draft else "FINAL APPROVED"),
        "approval_status": "APPROVED" if is_approved else "DRAFT, NOT APPROVED",
        "approved_with_known_open_issues": bool(approval_rec.get("approved_with_known_open_issues")),
        "pipeline_mode": pipeline_mode,
        "audience_mode": audience_mode or state.get("audience_mode") or "both",
        "same_model_review": bool(state.get("same_model_review") or rev_report.same_model_review),
        "json_roundtrip_verified": roundtrip_matches,
        "files": [blueprint_name, model_json_name, trace_csv_name, val_rev_name, meta_name, readme_name, *mmd_rel_paths],
    }
    meta_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    readme_lines = [
        "Enterprise Architect AI — Export Bundle",
        "========================================",
        f"Status: {metadata['approval_status']}",
        f"Mode: {metadata['mode']} ({metadata['watermark']})",
        "",
        "Included Files:",
        f"- {blueprint_name}: Human-readable Markdown enterprise architecture blueprint.",
        f"- {model_json_name}: Full typed Pydantic ArchitectureModel JSON (round-trip verified).",
        f"- {trace_csv_name}: Requirement-to-component traceability matrix CSV.",
        f"- {val_rev_name}: Deterministic validator report, model review verdict, and Checkpoint 2 decision.",
        f"- {meta_name}: Run metadata, models, watermark tags, and JSON round-trip flag.",
        "- diagrams/*.mmd: Structurally validated Mermaid diagram sources.",
    ]
    readme_path.write_text("\n".join(readme_lines) + "\n", encoding="utf-8")

    bundle_files = [
        (blueprint_path, blueprint_name),
        (model_json_path, model_json_name),
        (trace_csv_path, trace_csv_name),
        (val_rev_path, val_rev_name),
        (meta_path, meta_name),
        (readme_path, readme_name),
        *[(target_dir / rel, rel) for rel in mmd_rel_paths],
    ]
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for src_path, arcname in bundle_files:
            zf.write(src_path, arcname=arcname)

    return {
        "export_dir": str(target_dir),
        "zip_path": str(zip_path),
        "blueprint_path": str(blueprint_path),
        "model_json_path": str(model_json_path),
        "traceability_csv_path": str(trace_csv_path),
        "validation_and_review_path": str(val_rev_path),
        "run_metadata_path": str(meta_path),
        "readme_path": str(readme_path),
        "diagram_files": mmd_rel_paths,
        "archive_members": [arc for _p, arc in bundle_files],
        "is_draft": is_draft,
        "is_mock": is_mock,
        "json_roundtrip_verified": roundtrip_matches,
    }


def report_exporter_node(
    state: ArchitectState,
    settings: StudioSettings | None = None,
) -> dict[str, Any]:
    """Export final approved blueprint (or labeled DRAFT if not yet approved)."""
    cfg = settings or StudioSettings(demo_mode=True)
    result = export_ea_bundle(state, export_kind="auto", settings=cfg)
    logs = list(state.get("agent_logs") or [])
    mode_tag = " [MOCK]" if result["is_mock"] else ""
    draft_tag = " [DRAFT, NOT APPROVED]" if result["is_draft"] else ""
    logs.append(f"Report Exporter{mode_tag}{draft_tag}: Exported bundle to {Path(result['zip_path']).name}.")
    return {
        "exporter_output": result,
        "agent_logs": logs,
    }
