"""Streamlit UI for the Multi-Agent Content Studio (All 5 Packs + Core & Extension Agents)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from studio.agents.extensions import (
    run_analytics_agent,
    run_brand_deal_agent,
    run_comment_agent,
    run_localization_agent,
    run_repurpose_agent,
    run_scheduler_agent,
    run_storyboard_agent,
)
from studio.config import StudioSettings
from studio.graph.workflow import run_core_ideation, run_core_production
from studio.llm.client import StudioLLMClient
from studio.metrics import (
    append_audit_entry,
    load_audit_log,
    load_metrics,
    update_human_feedback,
)
from studio.packs.profiles import (
    ensure_seed_profiles,
    get_profile,
    get_sample_data_for_pack,
    list_profiles,
    save_profile,
)
from studio.packs.registry import get_pack, list_packs
from studio.rag.store import ProfileRAGStore
from studio.schemas import AuditEntry, BrandProfile, PackId
from studio.tools.exporter import export_package_bundle


st.set_page_config(
    page_title="Multi-Agent Content Studio",
    page_icon="🎬",
    layout="wide",
    initial_sidebar_state="expanded",
)

ensure_seed_profiles()


def _init_session_state() -> None:
    defaults: dict[str, Any] = {
        "core_state": None,
        "repurpose_out": None,
        "localization_out": None,
        "brand_deal_out": None,
        "scheduler_out": None,
        "comment_out": None,
        "analytics_out": None,
        "storyboard_out": None,
        "analytics_directives": [],
        "brief_input": "",
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


_init_session_state()


def _build_settings(
    *,
    api_key: str,
    model: str,
    reviewer_model: str,
    demo_mode: bool,
    enable_search: bool,
    enable_images: bool,
    max_revisions: int,
    pass_threshold: int,
    token_budget: int,
) -> StudioSettings:
    base = StudioSettings()
    if api_key.strip():
        base.gemini_api_key = api_key.strip()
    base.gemini_model = model
    base.reviewer_model = reviewer_model
    base.demo_mode = demo_mode
    base.enable_web_search = enable_search
    base.enable_image_generation = enable_images
    base.max_revision_rounds = max_revisions
    base.review_pass_threshold = pass_threshold
    base.token_budget = token_budget
    return base


# ---------------------------------------------------------------------------
# Sidebar: Pack Selector, Brand Profile, Gemini Settings & Loop Guardrails
# ---------------------------------------------------------------------------

with st.sidebar:
    st.title("🎬 Content Studio")
    st.caption("One multi-agent core engine • 5 specialized Packs")

    packs = list_packs()
    pack_labels = {p.pack_id: f"{p.name}" for p in packs}
    selected_pack_id: PackId = st.selectbox(
        "1. Select Pack",
        options=[p.pack_id for p in packs],
        format_func=lambda pid: pack_labels[pid],
    )
    active_pack = get_pack(selected_pack_id)
    st.caption(f"*{active_pack.tagline}*")

    pack_profiles = list_profiles(selected_pack_id)
    profile_ids = [p.profile_id for p in pack_profiles]
    profile_names = {p.profile_id: p.display_name for p in pack_profiles}
    selected_profile_id = st.selectbox(
        "2. Brand / Client Profile",
        options=profile_ids,
        format_func=lambda pid: profile_names[pid],
    )
    active_profile = get_profile(selected_profile_id)

    with st.expander("➕ Create New Brand / Client Profile"):
        new_pid = st.text_input("Profile ID (slug)", placeholder="e.g. client_c_cafe")
        new_pname = st.text_input("Display Name", placeholder="e.g. Aroma Cafe Pune")
        new_audience = st.text_input("Target Audience", value=active_profile.audience)
        new_tone = st.text_input("Brand Tone", value=active_profile.tone)
        if st.button("Create Profile", use_container_width=True):
            slug = new_pid.strip().lower().replace(" ", "_")
            if slug and new_pname.strip():
                created = BrandProfile(
                    profile_id=slug,
                    pack_id=selected_pack_id,
                    display_name=new_pname.strip(),
                    persona_summary=f"{new_pname.strip()} ({active_pack.name})",
                    audience=new_audience.strip(),
                    tone=new_tone.strip(),
                )
                save_profile(created)
                st.success(f"Created profile `{slug}`!")
                st.rerun()
            else:
                st.warning("Provide both a Profile ID and Display Name.")

    with st.expander("⚙️ Pack Onboarding & Voice Settings"):
        edit_audience = st.text_input("Audience", value=active_profile.audience, key=f"aud_{selected_profile_id}")
        edit_tone = st.text_input("Tone", value=active_profile.tone, key=f"tone_{selected_profile_id}")
        edit_style = st.text_area(
            "Fixed Visual Style Prompt",
            value=active_profile.visual_style_description,
            height=70,
            key=f"vis_{selected_profile_id}",
        )
        edit_guidelines = st.text_area(
            "Brand Guidelines",
            value=active_profile.brand_guidelines,
            height=80,
            key=f"guide_{selected_profile_id}",
        )
        updated_onboarding = dict(active_profile.onboarding_data)
        for field in active_pack.onboarding_fields:
            val = updated_onboarding.get(field.key, "")
            if field.multiline:
                updated_onboarding[field.key] = st.text_area(
                    field.label,
                    value=val,
                    placeholder=field.placeholder,
                    height=68,
                    key=f"ob_{selected_profile_id}_{field.key}",
                )
            else:
                updated_onboarding[field.key] = st.text_input(
                    field.label,
                    value=val,
                    placeholder=field.placeholder,
                    key=f"ob_{selected_profile_id}_{field.key}",
                )
        if st.button("Save Brand Profile", use_container_width=True):
            active_profile.audience = edit_audience
            active_profile.tone = edit_tone
            active_profile.visual_style_description = edit_style
            active_profile.brand_guidelines = edit_guidelines
            active_profile.onboarding_data = updated_onboarding
            save_profile(active_profile)
            st.success("Profile saved!")

    st.divider()
    st.subheader("3. Google Gemini & Guardrails")
    env_defaults = StudioSettings()
    api_key_input = st.text_input(
        "GEMINI_API_KEY (optional if in .env)",
        type="password",
        placeholder="Leave blank to use .env or Demo Mode",
    )
    has_key = bool((api_key_input or env_defaults.gemini_api_key).strip())
    force_demo = st.toggle(
        "Demo / Offline Mode",
        value=not has_key,
        help="Runs the full LangGraph pipeline locally with realistic pack outputs when no Gemini key is active.",
    )
    gemini_model = st.selectbox("Writer/Core Gemini Model", ["gemini-2.5-flash", "gemini-2.5-pro"])
    reviewer_model = st.selectbox(
        "Reviewer Model (Bias Reduction)",
        ["gemini-2.5-pro", "gemini-2.5-flash"],
        help="Use a different model for the Reviewer than the Writer to reduce self-grading bias.",
    )
    enable_search = st.checkbox("Enable Web Search / Grounding", value=True)
    enable_images = st.checkbox("Enable Gemini Imagen Generation", value=False)
    max_revisions = st.slider("Max Reviewer Loop Rounds", 1, 3, 2)
    pass_threshold = st.slider("Reviewer Pass Threshold (/10)", 6, 9, 8)
    token_budget = st.number_input("Token Budget Cap", min_value=10000, max_value=500000, value=120000, step=10000)

    settings = _build_settings(
        api_key=api_key_input,
        model=gemini_model,
        reviewer_model=reviewer_model,
        demo_mode=force_demo,
        enable_search=enable_search,
        enable_images=enable_images,
        max_revisions=max_revisions,
        pass_threshold=pass_threshold,
        token_budget=int(token_budget),
    )

    if settings.use_demo_mode():
        st.info("Running in **MOCK / Offline Demo Mode** (mock outputs, $0 API cost). Add `GEMINI_API_KEY` to switch to live Gemini.")
    else:
        st.success(f"Live **Google Gemini** active (`{settings.gemini_model}`)")

    if st.session_state["analytics_directives"]:
        st.divider()
        st.caption("📈 **Next-Week Analytics Directives Active:**")
        for d in st.session_state["analytics_directives"]:
            st.markdown(f"- {d}")


# ---------------------------------------------------------------------------
# Main Header & Tabs
# ---------------------------------------------------------------------------

st.title(f"Multi-Agent Content Studio — {active_pack.name}")
st.caption(
    f"Active Profile: **{active_profile.display_name}** | Target Audience: {active_profile.audience} | "
    f"Languages: {', '.join(active_profile.languages)}"
)

tabs = st.tabs(
    [
        "1. Content Studio (Core)",
        "2. Repurpose & Storyboard",
        "3. Translate & Localize",
        "4. Brand Deals & Compliance",
        "5. Scheduler, Comments & Analytics",
        "6. Brand Voice & RAG",
        "7. Metrics & Audit Log",
    ]
)


def _approved_title_and_body() -> tuple[str, str]:
    core = st.session_state.get("core_state") or {}
    fact_report = core.get("fact_check_report") or {}
    draft = core.get("draft_content") or {}
    title = fact_report.get("edited_title") or draft.get("title") or ""
    body = fact_report.get("edited_body") or draft.get("body") or ""
    return title, body


def _collect_extensions_dict() -> dict[str, Any]:
    return {
        "repurpose": st.session_state.get("repurpose_out"),
        "localization": st.session_state.get("localization_out"),
        "brand_deal": st.session_state.get("brand_deal_out"),
        "scheduler": st.session_state.get("scheduler_out"),
        "comments": st.session_state.get("comment_out"),
        "analytics": st.session_state.get("analytics_out"),
        "storyboard": st.session_state.get("storyboard_out"),
    }


# ---------------------------------------------------------------------------
# TAB 1: Core Multi-Agent Pipeline
# ---------------------------------------------------------------------------

with tabs[0]:
    col_brief, col_samples = st.columns([2.2, 1.2])
    with col_samples:
        st.markdown("**Quick Sample Briefs**")
        for idx, sample in enumerate(active_pack.sample_briefs):
            if st.button(f"Load Sample #{idx + 1}", key=f"sample_{selected_pack_id}_{idx}", use_container_width=True):
                st.session_state["brief_input"] = sample
                st.rerun()

    with col_brief:
        brief_text = st.text_area(
            "Enter your Content Brief",
            value=st.session_state["brief_input"] or active_pack.sample_briefs[0],
            height=110,
            placeholder="Describe the topic, target platform, audience, and tone...",
        )
        st.session_state["brief_input"] = brief_text

    c1, c2, c3 = st.columns([1.4, 1.4, 2.2])
    with c1:
        require_checkpoints = st.checkbox(
            "Human-in-the-loop Checkpoints",
            value=True,
            help="Pause after Manager ideation to pick an angle, and require sign-off before Publish.",
        )
    with c2:
        run_btn = st.button("🚀 Launch Content Studio", type="primary", use_container_width=True)
    with c3:
        if active_pack.requires_strict_approval:
            st.warning("Strict human compliance approval is enabled for this Pack.")

    if run_btn and brief_text.strip():
        with st.spinner("Manager Agent is planning tasks & researching angles..."):
            result_state = run_core_ideation(
                brief=brief_text.strip(),
                pack_id=selected_pack_id,
                profile_id=selected_profile_id,
                settings=settings,
                analytics_context=st.session_state["analytics_directives"],
                require_human_checkpoints=require_checkpoints,
            )
            st.session_state["core_state"] = result_state
            st.rerun()

    core = st.session_state.get("core_state")
    if core:
        stage = core.get("checkpoint_stage", "")
        # Live Agent Progress Board
        st.subheader("Live Agent Progress Board")
        agents_status = [
            ("Manager", bool(core.get("manager_plan"))),
            ("Researcher", bool(core.get("research_notes"))),
            ("Strategist", bool(core.get("strategy_outline"))),
            ("Writer", bool(core.get("draft_content"))),
            ("Editor", bool(core.get("fact_check_report"))),
            ("Reviewer", bool(core.get("reviewer_result"))),
            ("Designer", bool(core.get("designer_output"))),
            ("Publisher", bool(core.get("publisher_output"))),
        ]
        cols = st.columns(len(agents_status))
        for col, (name, done) in zip(cols, agents_status):
            badge = "✅" if done else ("⏳" if stage == "awaiting_topic_approval" and name == "Researcher" else "⬜")
            col.metric(name, badge)

        with st.expander("📜 Agent Execution Log", expanded=False):
            for entry in core.get("agent_logs", []):
                st.write(f"- {entry}")
            st.caption(
                f"Run ID: `{core.get('run_id')}` | Tokens Used: `{core.get('tokens_used', 0):,}` / `{core.get('token_budget', 0):,}`"
            )

        if core.get("grounding_dropped"):
            st.warning(
                "⚠️ Google Search grounding was dropped because the model rejected combining tools with structured JSON schema. "
                "Verify cited URLs carefully before publishing."
            )

        # Checkpoint 1: Topic Selection
        plan = core.get("manager_plan") or {}
        if stage == "awaiting_topic_approval" and plan.get("ideation_options"):
            st.info("⏸️ **Human Checkpoint 1:** Pick the topic angle you want the team to produce.")
            ideas = plan["ideation_options"]
            idea_cols = st.columns(len(ideas))
            for idx, idea in enumerate(ideas):
                with idea_cols[idx]:
                    with st.container(border=True):
                        st.markdown(f"**{idea.get('title')}**")
                        st.caption(f"Format: {idea.get('suggested_format')} | Competition: {idea.get('competition_level')}")
                        st.write(f"*Hook:* {idea.get('hook')}")
                        st.write(f"*Why it works:* {idea.get('why_it_works')}")
                        if st.button(
                            "Approve & Produce Package",
                            key=f"pick_{idea.get('idea_id')}",
                            type="primary",
                            use_container_width=True,
                        ):
                            with st.spinner("Running Researcher → Strategist → Writer ↔ Editor ↔ Reviewer → Designer → Publisher..."):
                                prod_state = run_core_production(core, idea["idea_id"], settings)
                                st.session_state["core_state"] = prod_state
                                st.rerun()

        # Full Core Package Results
        if core.get("fact_check_report"):
            reviewer = core.get("reviewer_result") or {}
            fact_report = core.get("fact_check_report") or {}
            research = core.get("research_notes") or {}
            strategy = core.get("strategy_outline") or {}
            designer = core.get("designer_output") or {}
            pub = core.get("publisher_output") or {}

            st.divider()
            m1, m2, m3, m4 = st.columns(4)
            m1.metric(
                "Final Reviewer Score",
                f"{reviewer.get('score', 0)}/10",
                delta=f"History: {' → '.join(str(s) for s in core.get('score_history', []))}",
            )
            m2.metric("Revision Rounds", len(core.get("score_history", [])))
            v_mode = fact_report.get("verification_mode", "deterministic_url_check")
            m3.metric(
                "Traceable Facts",
                f"{float(fact_report.get('traceable_fact_ratio', 1.0)):.0%}",
                delta="MOCK (URL check skipped)" if v_mode == "mock_skipped" else "URL Verified",
            )
            m4.metric("Tokens Used", f"{core.get('tokens_used', 0):,}")

            left_col, right_col = st.columns([1.6, 1.0])
            with left_col:
                st.subheader("📝 Edited & Fact-Checked Package")
                st.markdown(f"### {fact_report.get('edited_title', '')}")
                st.markdown(fact_report.get("edited_body", ""))
                st.markdown("**Social Caption:**")
                st.info(fact_report.get("edited_caption", ""))
                st.markdown(f"**Call to Action:** {fact_report.get('edited_cta', '')}")

            with right_col:
                st.subheader("🔍 Reviewer Rubric & Sources")
                rubric = reviewer.get("rubric") or {}
                if rubric:
                    st.dataframe(
                        pd.DataFrame(
                            [{"Dimension": k.replace("_", " ").title(), "Score (/10)": v} for k, v in rubric.items()]
                        ),
                        hide_index=True,
                        use_container_width=True,
                    )
                if reviewer.get("issues"):
                    st.warning("Issues noted: " + "; ".join(reviewer["issues"]))
                st.caption(f"Reviewer note: {reviewer.get('instructions', '')}")

                with st.expander("📌 Verified Research Facts & Sources", expanded=True):
                    for fact in research.get("facts", []):
                        st.markdown(
                            f"- **`[{fact.get('fact_id')}]`** {fact.get('claim')}  \n"
                            f"  *Source:* {fact.get('source_title')} ({fact.get('source_url')})"
                        )

                with st.expander("🧭 Strategy & SEO Outline"):
                    st.write(f"**Angle:** {strategy.get('chosen_angle', '')}")
                    st.write(f"**Posting Time:** {strategy.get('recommended_posting_time', '')}")
                    st.write(f"**Keywords:** {', '.join(strategy.get('seo_keywords', []))}")
                    st.write(f"**Thumbnail Concept:** {strategy.get('thumbnail_concept', '')}")

            st.subheader("🎨 Designer Visual Specs (Consistent Brand Style)")
            st.caption(f"Fixed Style Prefix: `{designer.get('fixed_style_prefix', '')}`")
            vis_cols = st.columns(max(1, len(designer.get("assets", []))))
            for vcol, asset in zip(vis_cols, designer.get("assets", [])):
                with vcol:
                    with st.container(border=True):
                        st.markdown(f"**{asset.get('purpose')}**")
                        st.write(f"*Layout:* {asset.get('layout_suggestion')}")
                        st.code(asset.get("image_prompt", ""), language=None)
                        img_path = asset.get("generated_image_path", "")
                        if img_path and Path(img_path).exists():
                            st.image(img_path, use_container_width=True)

            # Checkpoint 2: Human Final Sign-Off & Export
            st.divider()
            st.subheader("📤 Human Sign-Off & Export (Publisher)")
            if stage == "awaiting_final_approval":
                if st.button("✅ Approve Package for Publishing", type="primary"):
                    core["checkpoint_stage"] = "completed"
                    pub["ready_for_publish"] = True
                    core["publisher_output"] = pub
                    st.session_state["core_state"] = core
                    append_audit_entry(
                        AuditEntry(
                            run_id=core["run_id"],
                            pack_id=core["pack_id"],
                            profile_id=core["profile_id"],
                            actor="human_user",
                            action="final_package_approved",
                            details=f"Approved '{fact_report.get('edited_title', '')}' for publishing.",
                        )
                    )
                    update_human_feedback(core["run_id"], rating=5, approved=True)
                    st.success("Approved and logged to Audit Trail!")
                    st.rerun()
            else:
                st.success("✅ Human-approved & ready for publishing.")

            export_dir, zip_path = export_package_bundle(core, _collect_extensions_dict())
            d1, d2, d3 = st.columns(3)
            with d1:
                st.download_button(
                    "⬇️ Download Markdown (.md)",
                    data=pub.get("markdown_bundle", ""),
                    file_name=f"{core.get('run_id', 'package')}.md",
                    mime="text/markdown",
                    use_container_width=True,
                )
            with d2:
                st.download_button(
                    "⬇️ Download WordPress HTML",
                    data=pub.get("wordpress_html", ""),
                    file_name=f"{core.get('run_id', 'package')}.html",
                    mime="text/html",
                    use_container_width=True,
                )
            with d3:
                zip_bytes = Path(zip_path).read_bytes()
                st.download_button(
                    "⬇️ Download Full Bundle (.zip)",
                    data=zip_bytes,
                    file_name=f"{core.get('run_id', 'package')}.zip",
                    mime="application/zip",
                    use_container_width=True,
                )


# ---------------------------------------------------------------------------
# TAB 2: Repurpose & Storyboard Extensions
# ---------------------------------------------------------------------------

with tabs[1]:
    st.subheader("🔁 Repurpose Agent & 🎥 Storyboard Agent")
    default_title, default_body = _approved_title_and_body()
    source_title = st.text_input("Source Title", value=default_title or "Weekly Featured Script")
    source_body = st.text_area(
        "Approved Script / Article to Repurpose & Storyboard",
        value=default_body or "Run Tab 1 first or paste any approved script here.",
        height=180,
    )

    rc1, rc2 = st.columns(2)
    with rc1:
        if st.button("🔁 Run Repurpose Agent", type="primary", use_container_width=True):
            with st.spinner("Repurposing into multi-platform formats..."):
                rep_out, _ = run_repurpose_agent(
                    pack_id=selected_pack_id,
                    profile_id=selected_profile_id,
                    approved_title=source_title,
                    approved_body=source_body,
                    settings=settings,
                )
                st.session_state["repurpose_out"] = rep_out.model_dump()
    with rc2:
        if st.button("🎥 Generate Scene Storyboard", use_container_width=True):
            with st.spinner("Breaking script into scenes, B-roll & voiceover..."):
                sb_out, _ = run_storyboard_agent(
                    pack_id=selected_pack_id,
                    profile_id=selected_profile_id,
                    approved_title=source_title,
                    approved_body=source_body,
                    settings=settings,
                )
                st.session_state["storyboard_out"] = sb_out.model_dump()

    rep = st.session_state.get("repurpose_out")
    if rep:
        st.divider()
        st.markdown("### Multi-Platform Repurposed Package")
        r_tabs = st.tabs(["5 Reel Scripts", "X Thread", "LinkedIn Post", "Newsletter", "7-Day Stories", "Pack Extras"])
        with r_tabs[0]:
            for i, reel in enumerate(rep.get("reel_scripts", []), 1):
                st.markdown(f"**Reel {i}:** {reel}")
        with r_tabs[1]:
            for post in rep.get("x_thread", []):
                st.info(post)
        with r_tabs[2]:
            st.write(rep.get("linkedin_post", ""))
        with r_tabs[3]:
            st.write(rep.get("newsletter_draft", ""))
        with r_tabs[4]:
            for cap in rep.get("story_captions", []):
                st.markdown(f"- {cap}")
        with r_tabs[5]:
            for k, v in (rep.get("pack_specific_assets") or {}).items():
                st.markdown(f"**{k}:** {v}")

    sb = st.session_state.get("storyboard_out")
    if sb:
        st.divider()
        st.markdown("### 🎥 Video Storyboard & TTS Voiceover Script")
        scenes_df = pd.DataFrame(sb.get("scenes", []))
        if not scenes_df.empty:
            st.dataframe(scenes_df, hide_index=True, use_container_width=True)
        st.text_area("TTS / Recording Voiceover Script", value=sb.get("voiceover_script", ""), height=100)


# ---------------------------------------------------------------------------
# TAB 3: Localization Agent (Hindi/Hinglish, Gujarati, English + SRT)
# ---------------------------------------------------------------------------

with tabs[2]:
    st.subheader("🌐 Localization Agent (Regional Languages + Back-Translation + SRT)")
    loc_title, loc_body = _approved_title_and_body()
    loc_src_title = st.text_input("Source Title for Localization", value=loc_title or "Weekly Tech Guide")
    loc_src_body = st.text_area(
        "Source Content",
        value=loc_body or "68% of young Indian buyers prioritize real battery life and an in-box charger.",
        height=150,
    )
    langs = st.multiselect(
        "Target Languages",
        options=["Hindi (Hinglish)", "Gujarati", "English"],
        default=["Hindi (Hinglish)", "Gujarati", "English"],
    )
    if st.button("🌐 Translate & Localize", type="primary"):
        if langs:
            with st.spinner("Localizing & running back-translation fact check..."):
                loc_out, _ = run_localization_agent(
                    pack_id=selected_pack_id,
                    profile_id=selected_profile_id,
                    approved_title=loc_src_title,
                    approved_body=loc_src_body,
                    target_languages=langs,
                    settings=settings,
                )
                st.session_state["localization_out"] = loc_out.model_dump()

    loc_data = st.session_state.get("localization_out")
    if loc_data:
        for variant in loc_data.get("variants", []):
            with st.container(border=True):
                h1, h2 = st.columns([3, 1])
                h1.markdown(f"#### {variant.get('language')} — {variant.get('adapted_title')}")
                if variant.get("fact_preservation_passed"):
                    h2.success("Fact Check: PASSED")
                else:
                    h2.error("Fact Check: REVIEW NEEDED")
                st.write(variant.get("adapted_body", ""))
                st.caption(f"Back-translation check: {variant.get('back_translation_summary', '')}")
                for note in variant.get("cultural_notes", []):
                    st.markdown(f"- *{note}*")
                if variant.get("srt_subtitles"):
                    st.download_button(
                        f"⬇️ Download {variant.get('language')} Subtitles (.srt)",
                        data=variant["srt_subtitles"],
                        file_name=f"subtitles_{variant.get('language', 'lang').lower().replace(' ', '_')}.srt",
                        mime="text/plain",
                        key=f"srt_{variant.get('language')}",
                    )


# ---------------------------------------------------------------------------
# TAB 4: Brand-Deal & Compliance Agent
# ---------------------------------------------------------------------------

with tabs[3]:
    st.subheader("💼 Brand-Deal Agent & Disclosure Compliance")
    sample_data = get_sample_data_for_pack(selected_pack_id)
    if st.button("Load Sample Sponsor Email"):
        st.session_state["sponsor_email_box"] = sample_data["sponsor_email"]

    sponsor_email = st.text_area(
        "Paste Sponsor / Brand Inquiry Email",
        value=st.session_state.get("sponsor_email_box", sample_data["sponsor_email"]),
        height=180,
    )
    st.caption(f"Stored Rate Card: `{json.dumps(active_profile.rate_card)}`")

    if st.button("💼 Evaluate Deal, Price & Draft Script", type="primary"):
        with st.spinner("Checking rate card, compliance rules, and drafting reply + script..."):
            bd_out, _ = run_brand_deal_agent(
                pack_id=selected_pack_id,
                profile_id=selected_profile_id,
                sponsor_email=sponsor_email,
                settings=settings,
            )
            st.session_state["brand_deal_out"] = bd_out.model_dump()

    bd = st.session_state.get("brand_deal_out")
    if bd:
        if bd.get("compliance_issues"):
            for issue in bd["compliance_issues"]:
                st.error(f"⚠️ Compliance Alert: {issue}")
        if bd.get("has_required_ad_disclosure"):
            st.success("✅ Mandatory `#ad` disclosure verified in sponsored script.")

        bc1, bc2 = st.columns(2)
        with bc1:
            st.markdown(f"**Sponsor:** {bd.get('sponsor_name')}")
            st.markdown(f"**Suggested Price:** {bd.get('suggested_price')}")
            st.caption(bd.get("pricing_rationale", ""))
            st.text_area("Negotiation Reply Email Draft", value=bd.get("negotiation_reply_email", ""), height=220)
        with bc2:
            st.markdown(f"**Deliverables:** {', '.join(bd.get('deliverables_requested', []))}")
            st.text_area("Voice-Matched Sponsored Script", value=bd.get("sponsored_script", ""), height=260)


# ---------------------------------------------------------------------------
# TAB 5: Scheduler, Comments & Analytics Loop
# ---------------------------------------------------------------------------

with tabs[4]:
    st.subheader("📈 Analytics → 📅 Scheduler → 💬 Comment Agent")
    sample_data = get_sample_data_for_pack(selected_pack_id)

    # 1. Analytics Agent
    st.markdown("### 1. Analytics Agent (Weekly Learning Loop)")
    analytics_json_str = st.text_area(
        "Performance Data (JSON)",
        value=json.dumps(sample_data["analytics_data"], indent=2),
        height=140,
    )
    ac1, ac2 = st.columns(2)
    with ac1:
        if st.button("📊 Analyze Performance", type="primary", use_container_width=True):
            payload = json.loads(analytics_json_str)
            with st.spinner("Generating plain-language insights..."):
                an_out, _ = run_analytics_agent(
                    pack_id=selected_pack_id,
                    profile_id=selected_profile_id,
                    metrics_payload=payload,
                    settings=settings,
                )
                st.session_state["analytics_out"] = an_out.model_dump()
    with ac2:
        if st.session_state.get("analytics_out") and st.button(
            "🔁 Feed Insights into Next Week's Planning",
            use_container_width=True,
        ):
            directives = st.session_state["analytics_out"].get("planning_directives", [])
            st.session_state["analytics_directives"] = directives
            st.success(f"Loaded {len(directives)} planning directives into next week's Manager & Strategist!")

    an = st.session_state.get("analytics_out")
    if an:
        st.info(f"**Summary:** {an.get('summary')}  \n**Top Format:** {an.get('top_performing_format')}")
        for ins in an.get("insights", []):
            st.markdown(
                f"- **{ins.get('finding')}** ({ins.get('evidence')}) → *Next week:* {ins.get('next_week_recommendation')}"
            )

    st.divider()
    # 2. Scheduler Agent (Sandbox first)
    st.markdown("### 2. Scheduler Agent (Sandbox Mode First)")
    sched_title, _ = _approved_title_and_body()
    if st.button("📅 Propose Optimal Schedule (Sandbox)"):
        an_sum = (st.session_state.get("analytics_out") or {}).get("summary", "Use best historical audience times.")
        with st.spinner("Calculating optimal posting windows..."):
            sc_out, _ = run_scheduler_agent(
                pack_id=selected_pack_id,
                profile_id=selected_profile_id,
                approved_title=sched_title or "Weekly Package",
                analytics_summary=an_sum,
                settings=settings,
            )
            st.session_state["scheduler_out"] = sc_out.model_dump()

    sc = st.session_state.get("scheduler_out")
    if sc:
        st.warning("Sandbox Mode active: approve slots individually before queuing.")
        for idx, slot in enumerate(sc.get("slots", [])):
            s1, s2, s3 = st.columns([2.5, 1.5, 1])
            s1.markdown(f"**{slot['platform']}** — {slot['title']}  \n*{slot['rationale']}*")
            s2.write(f"🕒 `{slot['recommended_datetime']}`  \nStatus: `{slot['status']}`")
            if slot["status"] == "sandbox":
                if s3.button("Approve Queue", key=f"approve_slot_{idx}"):
                    slot["status"] = "approved_queue"
                    st.rerun()
            else:
                s3.success("Queued")

    st.divider()
    # 3. Comment Agent
    st.markdown("### 3. Comment Agent (Replies + Personal Escalations)")
    comments_str = st.text_area(
        "Recent Comments / Reviews (JSON)",
        value=json.dumps(sample_data["comments_json"], indent=2),
        height=140,
    )
    if st.button("💬 Draft Replies & Highlight Escalations"):
        c_payload = json.loads(comments_str)
        with st.spinner("Drafting replies and flagging personal escalations..."):
            cm_out, _ = run_comment_agent(
                pack_id=selected_pack_id,
                profile_id=selected_profile_id,
                comments_payload=c_payload,
                settings=settings,
            )
            st.session_state["comment_out"] = cm_out.model_dump()

    cm = st.session_state.get("comment_out")
    if cm:
        st.metric("Comments Flagged for Personal Attention", cm.get("personal_attention_count", 0))
        sorted_items = sorted(cm.get("items", []), key=lambda x: not x.get("needs_personal_attention", False))
        for item in sorted_items:
            with st.container(border=True):
                if item.get("needs_personal_attention"):
                    st.error(f"🚨 PERSONAL ATTENTION ({item.get('escalation_reason')})")
                st.markdown(f"**{item.get('author')}** ({item.get('platform')} | `{item.get('sentiment')}`): {item.get('comment_text')}")
                st.write(f"*Suggested reply:* {item.get('draft_reply')}")


# ---------------------------------------------------------------------------
# TAB 6: Brand Voice & Isolated RAG Knowledge Base
# ---------------------------------------------------------------------------

with tabs[5]:
    st.subheader(f"📚 Isolated Brand Voice RAG Store — `{active_profile.display_name}`")
    st.caption(
        f"Collection folder: `data/profiles/{active_profile.profile_id}/docs/` — "
        "strictly isolated per brand/client profile."
    )
    rag_store = ProfileRAGStore(active_profile.profile_id)
    llm_for_rag = StudioLLMClient(settings)

    u1, u2 = st.columns(2)
    with u1:
        uploaded = st.file_uploader("Upload past scripts, brand guides, or PDFs", type=["txt", "md", "pdf", "json"])
        if uploaded is not None and st.button("Save & Index Uploaded File"):
            rag_store.add_document(uploaded.name, uploaded.getvalue())
            rag_store.rebuild_index(llm_client=llm_for_rag)
            st.success(f"Indexed `{uploaded.name}`!")
            st.rerun()
    with u2:
        paste_name = st.text_input("Or save a pasted text snippet as filename", placeholder="my_past_script.txt")
        paste_body = st.text_area("Paste content sample", height=100)
        if st.button("Save & Index Snippet") and paste_name.strip() and paste_body.strip():
            fname = paste_name.strip() if "." in paste_name else f"{paste_name.strip()}.txt"
            rag_store.add_document(fname, paste_body)
            rag_store.rebuild_index(llm_client=llm_for_rag)
            st.success(f"Indexed `{fname}`!")
            st.rerun()

    st.markdown("**Indexed Documents**")
    docs = rag_store.list_documents()
    if docs:
        st.dataframe(pd.DataFrame(docs), hide_index=True, use_container_width=True)
    else:
        st.info("No documents indexed for this profile yet.")

    if st.button("🔄 Rebuild RAG Index"):
        recs = rag_store.rebuild_index(llm_client=llm_for_rag)
        st.success(f"Indexed {len(recs)} chunks.")

    test_q = st.text_input("Test Voice / Knowledge Retrieval Query", value="battery test tone and outro")
    if st.button("Search RAG Store") and test_q.strip():
        hits = rag_store.retrieve(test_q, top_k=3, llm_client=llm_for_rag)
        for h in hits:
            with st.container(border=True):
                st.caption(f"Source: `{h['source']}` | Similarity: `{h['score']}`")
                st.write(h["text"])


# ---------------------------------------------------------------------------
# TAB 7: Success Metrics & Audit Log (PDF 1 Section 9 + PDF 3 Enterprise Trust)
# ---------------------------------------------------------------------------

with tabs[6]:
    st.subheader("📊 Success Metrics & Compliance Audit Log")
    metrics = load_metrics()
    if metrics:
        df = pd.DataFrame([m.model_dump() for m in metrics])
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Total Studio Runs", len(df))
        k2.metric("Avg Final Reviewer Score", f"{df['final_score'].mean():.1f}/10")
        k3.metric("Avg Fact Traceability", f"{df['traceable_fact_ratio'].mean():.0%}")
        k4.metric("Avg Cost / Package", f"${df['estimated_cost_usd'].mean():.4f}")

        st.markdown("**Reviewer Score Trend Across Runs**")
        st.line_chart(df[["initial_score", "final_score"]])

        st.markdown("**Run History**")
        display_df = df.copy()
        display_df["mode"] = display_df["mode"].replace({"demo": "MOCK (offline)"})
        st.dataframe(
            display_df[
                [
                    "run_id",
                    "pack_id",
                    "profile_id",
                    "mode",
                    "revision_rounds",
                    "initial_score",
                    "final_score",
                    "traceable_fact_ratio",
                    "estimated_tokens",
                    "estimated_cost_usd",
                    "human_rating",
                    "human_approved",
                ]
            ],
            hide_index=True,
            use_container_width=True,
        )

        st.markdown("**Per-Agent Telemetry (Tokens, Latency, Retries & Model Cost)**")
        selected_tel_run = st.selectbox(
            "Inspect Run Telemetry",
            options=list(reversed(df["run_id"].tolist())),
            key="telemetry_run_select",
        )
        matched_metric = next((m for m in metrics if m.run_id == selected_tel_run), None)
        if matched_metric and matched_metric.agent_telemetry:
            tel_df = pd.DataFrame([t.model_dump() for t in matched_metric.agent_telemetry])
            st.dataframe(tel_df, hide_index=True, use_container_width=True)
        elif st.session_state.get("core_state") and st.session_state["core_state"].get("agent_telemetry"):
            tel_df = pd.DataFrame(st.session_state["core_state"]["agent_telemetry"])
            st.dataframe(tel_df, hide_index=True, use_container_width=True)
        else:
            st.caption("No per-agent telemetry recorded for this historical run.")

        with st.container(border=True):
            st.markdown("**Submit Human Quality Rating (1-5)**")
            rc_a, rc_b, rc_c = st.columns([2, 1, 1])
            target_run = rc_a.selectbox("Run ID", options=list(reversed(df["run_id"].tolist())))
            rating_val = rc_b.slider("Human Rating", 1, 5, 5)
            approved_val = rc_c.checkbox("Approved", value=True)
            if st.button("Save Human Rating"):
                update_human_feedback(target_run, rating_val, approved_val)
                st.success("Updated human rating!")
                st.rerun()
    else:
        st.info("No completed runs yet. Launch a package in Tab 1 to start tracking Reviewer score trends and costs.")

    st.divider()
    st.markdown("### 🔒 Compliance & Human Approval Audit Log")
    audit_entries = load_audit_log(limit=50)
    if audit_entries:
        st.dataframe(
            pd.DataFrame([a.model_dump() for a in audit_entries]),
            hide_index=True,
            use_container_width=True,
        )
    else:
        st.caption("No audit events recorded yet.")
