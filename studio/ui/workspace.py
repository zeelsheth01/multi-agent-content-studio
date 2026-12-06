"""Center Workspace view: chat-style brief composer, checkpoints, and 8 output tabs."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import streamlit as st

from studio.config import StudioSettings
from studio.graph.workflow import run_core_ideation, run_core_production
from studio.metrics import append_audit_entry, load_audit_log, update_human_feedback
from studio.schemas import AuditEntry, BrandProfile, PackConfig, PackId
from studio.tools.exporter import export_package_bundle
from studio.ui.components import (
    compute_agent_statuses,
    copyable_text_block,
    render_assistant_header,
    render_hero_greeting,
    render_live_trace,
    render_loading_skeleton,
    render_score_ring,
    render_source_cards,
    render_team_rail,
    render_user_message_bubble,
    show_friendly_error,
)
from studio.ui.extensions_tabs import (
    render_brand_deal_tab,
    render_localized_tab,
    render_repurpose_tab,
    render_schedule_tab,
    render_storyboard_tab,
)


def _approved_title_and_body() -> tuple[str, str]:
    core = st.session_state.get("core_state") or {}
    fact_report = core.get("fact_check_report") or {}
    draft = core.get("draft_content") or {}
    return (
        fact_report.get("edited_title") or draft.get("title") or "",
        fact_report.get("edited_body") or draft.get("body") or "",
    )


def _collect_extensions() -> dict[str, Any]:
    return {
        "repurpose": st.session_state.get("repurpose_out"),
        "localization": st.session_state.get("localization_out"),
        "brand_deal": st.session_state.get("brand_deal_out"),
        "scheduler": st.session_state.get("scheduler_out"),
        "comments": st.session_state.get("comment_out"),
        "analytics": st.session_state.get("analytics_out"),
        "storyboard": st.session_state.get("storyboard_out"),
    }


def _stream_into_placeholders(
    node_name: str,
    live_state: dict[str, Any],
    team_slot: Any,
    trace_slot: Any,
    status_box: Any,
) -> None:
    status_box.write(f"Completed **{node_name.title()}** (`{live_state.get('tokens_used', 0):,}` tokens)")
    with team_slot.container():
        render_team_rail(compute_agent_statuses(live_state, active_node=node_name, extensions=_collect_extensions()))
    with trace_slot.container():
        render_live_trace(live_state)


def render_workspace(
    *,
    active_pack: PackConfig,
    active_profile: BrandProfile,
    settings: StudioSettings,
    team_slot: Any,
    trace_slot: Any,
) -> None:
    """Render the Center Workspace column in a ChatGPT-inspired conversation flow."""
    pack_id: PackId = active_pack.pack_id
    profile_id = active_profile.profile_id
    core = st.session_state.get("core_state")

    if not core:
        render_hero_greeting(active_pack.name, active_profile.display_name)
    else:
        top_l, top_r = st.columns([3.0, 1.0])
        with top_l:
            st.markdown('<div class="ac-panel-header">Studio Thread</div>', unsafe_allow_html=True)
        with top_r:
            if st.button("＋ New brief", use_container_width=True):
                st.session_state["core_state"] = None
                st.session_state["brief_input"] = ""
                st.session_state["last_chip_applied"] = None
                st.rerun()

    with st.container(border=True):
        brief_text = st.text_area(
            "Ask your virtual content team",
            value=st.session_state["brief_input"] or active_pack.sample_briefs[0],
            height=88,
            placeholder="Message Content Studio — describe your topic, audience, format, and tone...",
            label_visibility="collapsed",
        )
        st.session_state["brief_input"] = brief_text
        b1, b2 = st.columns([1.6, 0.9])
        with b1:
            require_cp = st.checkbox("Human checkpoints (Topic + Final sign-off)", value=True)
        with b2:
            launch_btn = st.button("↑ Launch Content Studio", type="primary", use_container_width=True)

    chip_labels = [f"✦ {s[:52]}..." for s in active_pack.sample_briefs]
    picked_chip = st.pills(
        "Sample Briefs",
        options=chip_labels,
        default=None,
        label_visibility="collapsed",
        key=f"chips_{pack_id}",
    )
    if picked_chip and picked_chip in chip_labels:
        idx = chip_labels.index(picked_chip)
        if st.session_state.get("last_chip_applied") != picked_chip:
            st.session_state["brief_input"] = active_pack.sample_briefs[idx]
            st.session_state["last_chip_applied"] = picked_chip
            st.rerun()

    if launch_btn and brief_text.strip():
        try:
            with st.status("Running Manager ideation...", expanded=True) as status_box:
                render_loading_skeleton(2)
                result = run_core_ideation(
                    brief=brief_text.strip(),
                    pack_id=pack_id,
                    profile_id=profile_id,
                    settings=settings,
                    analytics_context=st.session_state["analytics_directives"],
                    require_human_checkpoints=require_cp,
                    on_node_update=lambda n, s: _stream_into_placeholders(n, s, team_slot, trace_slot, status_box),
                )
                status_box.update(label="Ideation ready", state="complete", expanded=False)
            st.session_state["core_state"] = result
            st.rerun()
        except Exception as exc:
            show_friendly_error("Unable to start studio run", exc)

    core = st.session_state.get("core_state")
    if not core:
        return

    render_user_message_bubble(core.get("brief") or brief_text)
    render_assistant_header("demo" if settings.use_demo_mode() else settings.gemini_model, core.get("run_id", ""))

    if core.get("grounding_dropped"):
        st.warning(
            "Google Search grounding was dropped because the model rejected tools + structured JSON schema. "
            "Verify source cards carefully."
        )

    stage = core.get("checkpoint_stage", "")
    plan = core.get("manager_plan") or {}
    if stage == "awaiting_topic_approval" and plan.get("ideation_options"):
        st.markdown('<div class="ac-panel-header">Checkpoint 1 · Approve Topic</div>', unsafe_allow_html=True)
        ideas = plan["ideation_options"]
        cols = st.columns(len(ideas))
        for col, idea in zip(cols, ideas):
            with col:
                with st.container(border=True):
                    st.markdown(f"**{idea.get('title')}**")
                    st.caption(f"{idea.get('suggested_format')} · competition: {idea.get('competition_level')}")
                    st.write(idea.get("hook", ""))
                    if st.button(
                        "Approve topic",
                        key=f"pick_{idea.get('idea_id')}",
                        type="primary",
                        use_container_width=True,
                    ):
                        try:
                            with st.status("Executing Writer ↔ Editor ↔ Reviewer pipeline...", expanded=True) as box:
                                prod = run_core_production(
                                    core,
                                    idea["idea_id"],
                                    settings,
                                    on_node_update=lambda n, s: _stream_into_placeholders(
                                        n, s, team_slot, trace_slot, box
                                    ),
                                )
                                box.update(label="Package complete", state="complete", expanded=False)
                            st.session_state["core_state"] = prod
                            st.rerun()
                        except Exception as exc:
                            show_friendly_error("Production pipeline failed", exc)

    if core.get("fact_check_report"):
        _render_output_tabs(core, active_pack, active_profile, settings)


def _render_output_tabs(
    core: dict[str, Any],
    active_pack: PackConfig,
    active_profile: BrandProfile,
    settings: StudioSettings,
) -> None:
    reviewer = core.get("reviewer_result") or {}
    fact_report = core.get("fact_check_report") or {}
    research = core.get("research_notes") or {}
    designer = core.get("designer_output") or {}
    pub = core.get("publisher_output") or {}
    pack_id: PackId = active_pack.pack_id
    profile_id = active_profile.profile_id
    title, body = _approved_title_and_body()

    tabs = st.tabs(["Draft", "Sources", "Visuals", "Repurposed", "Localized", "Brand deal", "Schedule", "Storyboard"])

    with tabs[0]:
        c_left, c_right = st.columns([1.45, 1.0])
        with c_left:
            st.markdown(f"### {title}")
            st.markdown(body)
            copyable_text_block("Social Caption (click copy icon)", fact_report.get("edited_caption", ""))
            copyable_text_block("Call to Action", fact_report.get("edited_cta", ""))
        with c_right:
            render_score_ring(
                int(reviewer.get("score", 0)),
                reviewer.get("rubric") or {},
                core.get("score_history") or [],
            )
            if reviewer.get("issues"):
                st.warning("Reviewer notes: " + "; ".join(reviewer["issues"]))
            _render_final_signoff(core, pub, fact_report)

    with tabs[1]:
        render_source_cards(research.get("facts", []), fact_report.get("verifications", []))

    with tabs[2]:
        st.caption(f"Fixed Style Prefix: `{designer.get('fixed_style_prefix', '')}`")
        for asset in designer.get("assets", []):
            with st.container(border=True):
                st.markdown(f"**{asset.get('purpose')}** — *{asset.get('layout_suggestion')}*")
                copyable_text_block("Image Prompt", asset.get("image_prompt", ""))
                img_path = asset.get("generated_image_path", "")
                if img_path and Path(img_path).exists():
                    st.image(img_path, use_container_width=True)

    with tabs[3]:
        render_repurpose_tab(pack_id, profile_id, title, body, settings)
    with tabs[4]:
        render_localized_tab(pack_id, profile_id, title, body, settings)
    with tabs[5]:
        render_brand_deal_tab(pack_id, profile_id, settings)
    with tabs[6]:
        render_schedule_tab(pack_id, profile_id, title, settings)
    with tabs[7]:
        render_storyboard_tab(pack_id, profile_id, title, body, settings)


def _render_final_signoff(core: dict[str, Any], pub: dict[str, Any], fact_report: dict[str, Any]) -> None:
    st.markdown('<div class="ac-panel-header">Checkpoint 2 · Final Sign-Off</div>', unsafe_allow_html=True)
    stage = core.get("checkpoint_stage", "")
    if pub.get("verification_gate_blocked"):
        st.error(pub.get("blocked_reason") or "Blocked by claim-level verification gate.")
    elif stage == "awaiting_final_approval":
        if st.button("Approve", type="primary", use_container_width=True):
            _record_signoff(core, pub, fact_report, action="final_package_approved", status="completed", approved=True)
            st.rerun()
        a2, a3 = st.columns([1.45, 1.0])
        if a2.button("Request changes", use_container_width=True):
            _record_signoff(core, pub, fact_report, action="changes_requested", status="changes_requested", approved=False)
            st.rerun()
        if a3.button("Reject", use_container_width=True):
            _record_signoff(core, pub, fact_report, action="package_rejected", status="rejected", approved=False)
            st.rerun()
    elif stage == "changes_requested":
        st.warning("Changes requested — edit your brief and re-run.")
    elif stage == "rejected":
        st.error("Package rejected and logged to audit trail.")
    else:
        st.success("Approved for publishing")

    _, zip_path = export_package_bundle(core, _collect_extensions())
    st.download_button(
        "⬇️ Download package (ZIP)",
        data=Path(zip_path).read_bytes(),
        file_name=f"{core.get('run_id', 'package')}.zip",
        mime="application/zip",
        use_container_width=True,
    )

    recent_audit = [a.model_dump() for a in load_audit_log(limit=5) if a.run_id == core.get("run_id")]
    if recent_audit:
        with st.expander("Audit log entry", expanded=False):
            st.json(recent_audit[0])


def _record_signoff(
    core: dict[str, Any],
    pub: dict[str, Any],
    fact_report: dict[str, Any],
    *,
    action: str,
    status: str,
    approved: bool,
) -> None:
    core["checkpoint_stage"] = status
    pub["ready_for_publish"] = approved
    core["publisher_output"] = pub
    st.session_state["core_state"] = core
    append_audit_entry(
        AuditEntry(
            run_id=core["run_id"],
            pack_id=core["pack_id"],
            profile_id=core["profile_id"],
            actor="human_user",
            action=action,
            details=f"{action}: '{fact_report.get('edited_title', '')}'.",
        )
    )
    update_human_feedback(core["run_id"], rating=5 if approved else 2, approved=approved)
