"""Extension agent output tabs for the Center Workspace."""

from __future__ import annotations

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
from studio.packs.profiles import get_sample_data_for_pack
from studio.schemas import PackId
from studio.ui.components import copyable_text_block, render_empty_state, show_friendly_error


def render_repurpose_tab(pack_id: PackId, profile_id: str, title: str, body: str, settings: StudioSettings) -> None:
    if st.button("🔁 Generate Repurposed Package", type="primary"):
        try:
            with st.spinner("Repurposing across platforms..."):
                rep, _ = run_repurpose_agent(
                    pack_id=pack_id,
                    profile_id=profile_id,
                    approved_title=title,
                    approved_body=body,
                    settings=settings,
                )
                st.session_state["repurpose_out"] = rep.model_dump()
                st.rerun()
        except Exception as exc:
            show_friendly_error("Repurpose failed", exc)
    rep = st.session_state.get("repurpose_out")
    if rep:
        copyable_text_block("5 Reel Scripts", "\n\n".join(rep.get("reel_scripts", [])))
        copyable_text_block("X Thread", "\n".join(rep.get("x_thread", [])))
        copyable_text_block("LinkedIn Post", rep.get("linkedin_post", ""))
        copyable_text_block("Newsletter Draft", rep.get("newsletter_draft", ""))
        copyable_text_block("7-Day Story Captions", "\n".join(rep.get("story_captions", [])))
    else:
        render_empty_state("No repurposed assets yet", "Click Generate Repurposed Package above.")


def render_localized_tab(pack_id: PackId, profile_id: str, title: str, body: str, settings: StudioSettings) -> None:
    langs = st.multiselect(
        "Target Languages",
        ["Hindi (Hinglish)", "Gujarati", "English"],
        default=["Hindi (Hinglish)", "Gujarati", "English"],
    )
    if st.button("🌐 Localize & Generate SRT", type="primary") and langs:
        try:
            with st.spinner("Translating and verifying facts..."):
                loc, _ = run_localization_agent(
                    pack_id=pack_id,
                    profile_id=profile_id,
                    approved_title=title,
                    approved_body=body,
                    target_languages=langs,
                    settings=settings,
                )
                st.session_state["localization_out"] = loc.model_dump()
                st.rerun()
        except Exception as exc:
            show_friendly_error("Localization failed", exc)
    loc = st.session_state.get("localization_out")
    if loc:
        for v in loc.get("variants", []):
            with st.container(border=True):
                st.markdown(f"**{v.get('language')}** — {v.get('adapted_title')}")
                st.caption(v.get("back_translation_summary", ""))
                copyable_text_block("Adapted Script", v.get("adapted_body", ""))
                if v.get("srt_subtitles"):
                    st.download_button(
                        f"⬇️ Download {v.get('language')} SRT",
                        data=v["srt_subtitles"],
                        file_name=f"subtitles_{v.get('language', 'lang').lower().replace(' ', '_')}.srt",
                        key=f"dl_srt_{v.get('language')}",
                    )
    else:
        render_empty_state("No localized variants yet", "Choose languages and click Localize & Generate SRT.")


def render_brand_deal_tab(pack_id: PackId, profile_id: str, settings: StudioSettings) -> None:
    sample = get_sample_data_for_pack(pack_id)
    sponsor_email = st.text_area("Sponsor Email", value=sample["sponsor_email"], height=130)
    if st.button("💼 Evaluate Deal & #ad Compliance", type="primary"):
        try:
            with st.spinner("Evaluating rate card and disclosures..."):
                bd, _ = run_brand_deal_agent(
                    pack_id=pack_id,
                    profile_id=profile_id,
                    sponsor_email=sponsor_email,
                    settings=settings,
                )
                st.session_state["brand_deal_out"] = bd.model_dump()
                st.rerun()
        except Exception as exc:
            show_friendly_error("Brand-deal evaluation failed", exc)
    bd = st.session_state.get("brand_deal_out")
    if bd:
        for issue in bd.get("compliance_issues", []):
            st.error(f"Compliance Alert: {issue}")
        st.success(f"Suggested Price: {bd.get('suggested_price')}")
        copyable_text_block("Negotiation Reply", bd.get("negotiation_reply_email", ""))
        copyable_text_block("Sponsored Script", bd.get("sponsored_script", ""))
    else:
        render_empty_state("No sponsor deal evaluated", "Paste a sponsor email and evaluate above.")


def render_schedule_tab(pack_id: PackId, profile_id: str, title: str, settings: StudioSettings) -> None:
    sample = get_sample_data_for_pack(pack_id)
    sc1, sc2, sc3 = st.columns(3)
    if sc1.button("📈 Run Analytics", use_container_width=True):
        an, _ = run_analytics_agent(
            pack_id=pack_id,
            profile_id=profile_id,
            metrics_payload=sample["analytics_data"],
            settings=settings,
        )
        st.session_state["analytics_out"] = an.model_dump()
        st.session_state["analytics_directives"] = an.planning_directives
    if sc2.button("📅 Propose Schedule", use_container_width=True):
        an_sum = (st.session_state.get("analytics_out") or {}).get("summary", "Use peak audience windows.")
        sc, _ = run_scheduler_agent(
            pack_id=pack_id,
            profile_id=profile_id,
            approved_title=title or "Weekly Package",
            analytics_summary=an_sum,
            settings=settings,
        )
        st.session_state["scheduler_out"] = sc.model_dump()
    if sc3.button("💬 Draft Comment Replies", use_container_width=True):
        cm, _ = run_comment_agent(
            pack_id=pack_id,
            profile_id=profile_id,
            comments_payload=sample["comments_json"],
            settings=settings,
        )
        st.session_state["comment_out"] = cm.model_dump()

    if st.session_state.get("scheduler_out"):
        st.dataframe(pd.DataFrame(st.session_state["scheduler_out"].get("slots", [])), hide_index=True, use_container_width=True)
    if st.session_state.get("comment_out"):
        st.dataframe(pd.DataFrame(st.session_state["comment_out"].get("items", [])), hide_index=True, use_container_width=True)
    if st.session_state.get("analytics_out"):
        st.info(st.session_state["analytics_out"].get("summary", ""))
    if not any(st.session_state.get(k) for k in ("scheduler_out", "comment_out", "analytics_out")):
        render_empty_state("Growth Ops Ready", "Run Analytics, Propose Schedule (sandbox), or Draft Comment Replies.")


def render_storyboard_tab(pack_id: PackId, profile_id: str, title: str, body: str, settings: StudioSettings) -> None:
    if st.button("🎥 Generate Storyboard", type="primary"):
        try:
            with st.spinner("Creating scenes & B-roll cues..."):
                sb, _ = run_storyboard_agent(
                    pack_id=pack_id,
                    profile_id=profile_id,
                    approved_title=title,
                    approved_body=body,
                    settings=settings,
                )
                st.session_state["storyboard_out"] = sb.model_dump()
                st.rerun()
        except Exception as exc:
            show_friendly_error("Storyboard failed", exc)
    sb = st.session_state.get("storyboard_out")
    if sb:
        st.dataframe(pd.DataFrame(sb.get("scenes", [])), hide_index=True, use_container_width=True)
        copyable_text_block("TTS Voiceover Script", sb.get("voiceover_script", ""))
    else:
        render_empty_state("No storyboard yet", "Click Generate Storyboard above.")
