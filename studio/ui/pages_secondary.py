"""Secondary console pages: Metrics & Audit, Brand Voice & RAG, and Settings Sidebar."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from studio.config import BASE_DIR, StudioSettings
from studio.llm.client import StudioLLMClient
from studio.metrics import filter_real_metrics, load_audit_log, load_metrics, update_human_feedback
from studio.packs.profiles import save_profile
from studio.rag.store import ProfileRAGStore
from studio.schemas import BrandProfile, PackConfig
from studio.ui.components import render_empty_state


def render_settings_sidebar(active_pack: PackConfig, active_profile: BrandProfile) -> StudioSettings:
    """Render sidebar settings for Gemini keys, Reviewer model, guardrails, and Pack onboarding."""
    with st.sidebar:
        st.markdown('<div class="ac-panel-header">Console Controls</div>', unsafe_allow_html=True)
        env_defaults = StudioSettings()
        api_key_input = st.text_input(
            "GEMINI_API_KEY",
            type="password",
            placeholder="Optional if set in .env",
        )
        has_key = bool((api_key_input or env_defaults.gemini_api_key).strip())
        force_demo = st.toggle(
            "Demo Mode (mock outputs)",
            value=not has_key,
            help="Runs offline mock outputs when no Gemini key is active.",
        )
        gemini_model = st.selectbox(
            "Writer/Core Model",
            ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-4-hydrogen"],
        )
        reviewer_model = st.selectbox(
            "Reviewer Model",
            ["gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.5-flash-lite"],
        )
        enable_search = st.checkbox("Web Search / Grounding", value=True)
        enable_images = st.checkbox("Gemini Image Generation (gemini-3.1-flash-image)", value=False)
        max_revisions = st.slider("Max Review Rounds", 1, 3, 2)
        pass_threshold = st.slider("Pass Threshold (/10)", 6, 9, 8)
        token_budget = st.number_input("Token Budget", min_value=10000, max_value=500000, value=120000, step=10000)

        with st.expander("Pack Onboarding & Brand Voice"):
            edit_aud = st.text_input("Audience", value=active_profile.audience, key=f"aud_{active_profile.profile_id}")
            edit_tone = st.text_input("Tone", value=active_profile.tone, key=f"tone_{active_profile.profile_id}")
            edit_style = st.text_area(
                "Visual Style Prefix",
                value=active_profile.visual_style_description,
                height=68,
                key=f"vis_{active_profile.profile_id}",
            )
            edit_guide = st.text_area(
                "Brand Guidelines",
                value=active_profile.brand_guidelines,
                height=72,
                key=f"guide_{active_profile.profile_id}",
            )
            updated_ob = dict(active_profile.onboarding_data)
            for field in active_pack.onboarding_fields:
                updated_ob[field.key] = st.text_input(
                    field.label,
                    value=updated_ob.get(field.key, ""),
                    key=f"ob_{active_profile.profile_id}_{field.key}",
                )
            if st.button("Save Brand Profile", use_container_width=True):
                active_profile.audience = edit_aud
                active_profile.tone = edit_tone
                active_profile.visual_style_description = edit_style
                active_profile.brand_guidelines = edit_guide
                active_profile.onboarding_data = updated_ob
                save_profile(active_profile)
                st.success("Profile saved!")

    settings = StudioSettings()
    if api_key_input.strip():
        settings.gemini_api_key = api_key_input.strip()
    settings.gemini_model = gemini_model
    settings.reviewer_model = reviewer_model
    settings.demo_mode = force_demo
    settings.enable_web_search = enable_search
    settings.enable_image_generation = enable_images
    settings.max_revision_rounds = max_revisions
    settings.review_pass_threshold = pass_threshold
    settings.token_budget = int(token_budget)
    return settings


def render_metrics_and_audit_page() -> None:
    """Render Metrics & Audit view: run history, per-agent cost/latency chart, and eval results."""
    st.markdown('<div class="ac-panel-header">Metrics & Compliance Audit</div>', unsafe_allow_html=True)
    metrics = load_metrics()
    real_metrics = filter_real_metrics(metrics)
    if metrics:
        df = pd.DataFrame([m.model_dump() for m in metrics])
        real_df = pd.DataFrame([m.model_dump() for m in real_metrics]) if real_metrics else pd.DataFrame()
        mock_mask = df["is_mock"].fillna(False) | df["mode"].isin(["demo", "MOCK"])
        mock_df = df[mock_mask].copy()

        k1, k2, k3, k4 = st.columns(4)
        if not real_df.empty:
            k1.metric("Live Runs (excl. MOCK)", len(real_df))
            k2.metric("Avg Reviewer Score", f"{real_df['final_score'].mean():.1f}/10")
            k3.metric("Avg Coverage / Traceability", f"{real_df['traceable_fact_ratio'].mean():.0%}")
            k4.metric("Avg Cost / Run", f"${real_df['estimated_cost_usd'].mean():.5f}")
        else:
            k1.metric("Live Runs (excl. MOCK)", 0)
            k2.metric("Avg Reviewer Score", "N/A")
            k3.metric("Avg Coverage / Traceability", "N/A")
            k4.metric("Avg Cost / Run", "$0.00000")
            st.info("Offline MOCK / demo runs are excluded from real KPIs and live results tables.")

        if not real_df.empty:
            st.markdown("**Live Run History**")
            st.dataframe(
                real_df[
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

        if not mock_df.empty:
            mock_df["mode"] = "MOCK (offline)"
            with st.expander(f"Offline MOCK Runs ({len(mock_df)}) — Excluded from Real Metrics", expanded=real_df.empty):
                st.dataframe(
                    mock_df[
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

        # Per-agent cost & latency chart
        tel_rows = [t.model_dump() for m in metrics for t in m.agent_telemetry]
        if tel_rows:
            tel_df = pd.DataFrame(tel_rows)
            c1, c2 = st.columns(2)
            with c1:
                st.markdown("**Per-Agent Avg Latency (ms)**")
                st.bar_chart(tel_df.groupby("agent")["latency_ms"].mean())
            with c2:
                st.markdown("**Per-Agent Total Cost (USD)**")
                st.bar_chart(tel_df.groupby("agent")["estimated_cost_usd"].sum())

        with st.container(border=True):
            st.markdown("**Submit Human Quality Rating (1-5)**")
            rc1, rc2, rc3 = st.columns([2, 1, 1])
            target_run = rc1.selectbox("Run ID", options=list(reversed(df["run_id"].tolist())))
            rating_val = rc2.slider("Rating", 1, 5, 5)
            approved_val = rc3.checkbox("Approved", value=True)
            if st.button("Save Human Rating"):
                update_human_feedback(target_run, rating_val, approved_val)
                st.success("Saved human rating!")
                st.rerun()
    else:
        render_empty_state("No runs recorded yet", "Launch a run in Mission Control to populate metrics.")

    st.divider()
    st.markdown("**Evaluation Results (`evals/results`)**")
    results_dir = BASE_DIR / "evals" / "results"
    csv_files = sorted(results_dir.glob("*.csv"), reverse=True) if results_dir.exists() else []
    if csv_files:
        chosen = st.selectbox("Select Eval Result File", options=[f.name for f in csv_files])
        chosen_path = results_dir / chosen
        if chosen.startswith("MOCK_"):
            st.warning("Viewing MOCK evaluation results (offline demo mode).")
        st.dataframe(pd.read_csv(chosen_path), hide_index=True, use_container_width=True)
        md_candidate = chosen_path.with_name(chosen_path.stem + "_summary.md")
        if md_candidate.exists():
            with st.expander("Summary Markdown", expanded=False):
                st.markdown(md_candidate.read_text(encoding="utf-8"))
    else:
        render_empty_state("No eval results yet", "Run `python evals/run_evals.py --mode demo` to generate evals.")

    st.divider()
    st.markdown("**Judge Calibration & Golden Checks**")
    cal_files = sorted(results_dir.glob("*calibration_*.md"), reverse=True) if results_dir.exists() else []
    if cal_files:
        cal_file = cal_files[0]
        if cal_file.name.startswith("MOCK_"):
            st.warning(f"Latest calibration report is MOCK (`{cal_file.name}`).")
        with st.expander(f"Calibration Report: {cal_file.name}", expanded=False):
            st.markdown(cal_file.read_text(encoding="utf-8"))
    else:
        st.caption("Run `python evals/calibrate_judge.py --mode demo` to generate a golden & calibration report.")

    st.divider()
    st.markdown("**Compliance & Human Approval Audit Log**")
    audit_entries = load_audit_log(limit=50)
    if audit_entries:
        st.dataframe(pd.DataFrame([a.model_dump() for a in audit_entries]), hide_index=True, use_container_width=True)
    else:
        st.caption("No audit events recorded yet.")


def render_rag_page(active_profile: BrandProfile, settings: StudioSettings) -> None:
    """Render isolated per-profile Brand Voice & RAG store management view."""
    st.markdown(f'<div class="ac-panel-header">Brand Voice RAG · {active_profile.display_name}</div>', unsafe_allow_html=True)
    rag_store = ProfileRAGStore(active_profile.profile_id)
    llm = StudioLLMClient(settings)

    u1, u2 = st.columns(2)
    with u1:
        uploaded = st.file_uploader("Upload scripts, brand guides, or PDFs", type=["txt", "md", "pdf", "json"])
        if uploaded is not None and st.button("Save & Index File"):
            rag_store.add_document(uploaded.name, uploaded.getvalue())
            rag_store.rebuild_index(llm_client=llm)
            st.success(f"Indexed `{uploaded.name}`!")
            st.rerun()
    with u2:
        paste_name = st.text_input("Snippet filename", placeholder="voice_sample.txt")
        paste_body = st.text_area("Paste brand sample", height=96)
        if st.button("Save & Index Snippet") and paste_name.strip() and paste_body.strip():
            fname = paste_name.strip() if "." in paste_name else f"{paste_name.strip()}.txt"
            rag_store.add_document(fname, paste_body)
            rag_store.rebuild_index(llm_client=llm)
            st.success(f"Indexed `{fname}`!")
            st.rerun()

    docs = rag_store.list_documents()
    if docs:
        st.dataframe(pd.DataFrame(docs), hide_index=True, use_container_width=True)
    else:
        render_empty_state("No indexed documents", "Upload a brand guide or past script to train voice retrieval.")

    query = st.text_input("Test Voice Retrieval Query", value="battery test tone and outro")
    if st.button("Search RAG Store") and query.strip():
        for h in rag_store.retrieve(query, top_k=3, llm_client=llm):
            with st.container(border=True):
                st.caption(f"Source: `{h['source']}` · score: `{h['score']}`")
                st.write(h["text"])
