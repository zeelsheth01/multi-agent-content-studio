"""Agent Console entrypoint for Multi-Agent Content Studio."""

from __future__ import annotations

from typing import Any

import streamlit as st

from studio.packs.profiles import ensure_seed_profiles, get_profile, list_profiles
from studio.packs.registry import get_pack, list_packs
from studio.schemas import PackId
from studio.ui.components import (
    compute_agent_statuses,
    render_live_trace,
    render_team_rail,
    render_top_header,
)
from studio.ui.pages_secondary import (
    render_metrics_and_audit_page,
    render_rag_page,
    render_settings_sidebar,
)
from studio.ui.styles import inject_console_css
from studio.ui.workspace import render_workspace

st.set_page_config(
    page_title="Multi-Agent Content Studio · Agent Console",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="collapsed",
)

ensure_seed_profiles()


def _init_state() -> None:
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
        "theme_mode": "dark",
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


_init_state()

# Top bar controls: Pack, Profile, Navigation, Theme
packs = list_packs()
pack_labels = {p.pack_id: p.name for p in packs}

ctrl_pack, ctrl_prof, ctrl_nav, ctrl_theme = st.columns([1.2, 1.5, 1.7, 0.7])
with ctrl_pack:
    selected_pack_id: PackId = st.selectbox(
        "Pack",
        options=[p.pack_id for p in packs],
        format_func=lambda pid: pack_labels[pid],
        label_visibility="collapsed",
    )
active_pack = get_pack(selected_pack_id)
pack_profiles = list_profiles(selected_pack_id)
profile_names = {p.profile_id: p.display_name for p in pack_profiles}

with ctrl_prof:
    selected_profile_id = st.selectbox(
        "Profile",
        options=[p.profile_id for p in pack_profiles],
        format_func=lambda pid: profile_names[pid],
        label_visibility="collapsed",
    )
active_profile = get_profile(selected_profile_id)

with ctrl_nav:
    active_view = st.segmented_control(
        "View",
        options=["Mission Control", "Metrics & Audit", "Brand Voice & RAG"],
        default="Mission Control",
        label_visibility="collapsed",
    )

with ctrl_theme:
    light_on = st.toggle("☀️ Light", value=st.session_state["theme_mode"] == "light")
    st.session_state["theme_mode"] = "light" if light_on else "dark"

inject_console_css(st.session_state["theme_mode"])
settings = render_settings_sidebar(active_pack, active_profile)
render_top_header(
    is_demo=settings.use_demo_mode(),
    model_name=settings.gemini_model,
    pack_name=active_pack.name,
    profile_name=active_profile.display_name,
)

if active_view == "Metrics & Audit":
    render_metrics_and_audit_page()
elif active_view == "Brand Voice & RAG":
    render_rag_page(active_profile, settings)
else:
    extensions_snapshot = {
        "repurpose": st.session_state.get("repurpose_out"),
        "localization": st.session_state.get("localization_out"),
        "brand_deal": st.session_state.get("brand_deal_out"),
        "scheduler": st.session_state.get("scheduler_out"),
        "comments": st.session_state.get("comment_out"),
        "analytics": st.session_state.get("analytics_out"),
        "storyboard": st.session_state.get("storyboard_out"),
    }
    col_left, col_center, col_right = st.columns([0.85, 2.55, 1.0], gap="medium")
    with col_left:
        team_slot = st.empty()
        with team_slot.container():
            render_team_rail(compute_agent_statuses(st.session_state.get("core_state"), extensions=extensions_snapshot))
    with col_right:
        trace_slot = st.empty()
        with trace_slot.container():
            render_live_trace(st.session_state.get("core_state"))
    with col_center:
        render_workspace(
            active_pack=active_pack,
            active_profile=active_profile,
            settings=settings,
            team_slot=team_slot,
            trace_slot=trace_slot,
        )
