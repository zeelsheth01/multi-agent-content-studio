"""Reusable UI components for the Agent Console."""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

CORE_AGENTS: list[tuple[str, str, str, str]] = [
    ("manager", "🧭", "Manager", "Task planner & ideation"),
    ("researcher", "🔎", "Researcher", "Web search + RAG facts"),
    ("strategist", "🎯", "Strategist", "Angle, SEO & outline"),
    ("writer", "✍️", "Writer", "Grounded draft & edits"),
    ("editor", "🧪", "Editor", "URL verify & polish"),
    ("reviewer", "⚖️", "Reviewer", "Rubric judge (1-10)"),
    ("designer", "🎨", "Designer", "Consistent visual prompts"),
    ("publisher", "📦", "Publisher", "MD, HTML & ZIP bundle"),
]

EXTENSION_AGENTS: list[tuple[str, str, str, str]] = [
    ("repurpose", "🔁", "Repurpose", "Reels, X, LinkedIn, mail"),
    ("localization", "🌐", "Localization", "Hindi/Gujarati + SRT"),
    ("brand_deal", "💼", "Brand-Deal", "Rate card & #ad check"),
    ("scheduler", "📅", "Scheduler", "Sandbox posting queue"),
    ("comment", "💬", "Comment", "Replies & escalations"),
    ("analytics", "📈", "Analytics", "Weekly learning loop"),
    ("storyboard", "🎥", "Storyboard", "Shots, B-roll & TTS"),
]


_SPARKLE_SVG = (
    '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M12 3l1.9 5.8a2 2 0 0 0 1.3 1.3L21 12l-5.8 1.9a2 2 0 0 0-1.3 1.3L12 21l-1.9-5.8a2 2 0 0 0-1.3-1.3L3 12l5.8-1.9a2 2 0 0 0 1.3-1.3z"/>'
    "</svg>"
)


def render_top_header(is_demo: bool, model_name: str, pack_name: str, profile_name: str) -> None:
    """Render a minimal ChatGPT-style top bar with model pill and LIVE / DEMO status."""
    if is_demo:
        badge_html = '<span class="ac-badge ac-badge-demo">● DEMO · mock outputs</span>'
    else:
        safe_model = html.escape(model_name)
        badge_html = f'<span class="ac-badge ac-badge-live">● {safe_model}</span>'

    st.markdown(
        f"""
        <div class="ac-topbar">
          <div class="ac-brand">
            <span class="ac-logo">{_SPARKLE_SVG}</span>
            <div>
              <div class="ac-title">Content Studio</div>
              <div class="ac-subtitle">{html.escape(pack_name)} · {html.escape(profile_name)}</div>
            </div>
          </div>
          <div>{badge_html}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_hero_greeting(pack_name: str, profile_name: str) -> None:
    """Render ChatGPT's centered greeting prompt above the composer."""
    st.markdown(
        f"""
        <div class="ac-hero">
          <div class="ac-hero-title">What are we creating today?</div>
          <div class="ac-hero-sub">{html.escape(pack_name)} · Brand voice: <strong>{html.escape(profile_name)}</strong></div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_user_message_bubble(brief_text: str) -> None:
    """Render the submitted user brief as a right-aligned ChatGPT message bubble."""
    safe = html.escape(brief_text).replace("\n", "<br/>")
    st.markdown(
        f'<div class="ac-user-row"><div class="ac-user-bubble">{safe}</div></div>',
        unsafe_allow_html=True,
    )


def render_assistant_header(model_name: str, run_id: str) -> None:
    """Render the left-aligned ChatGPT assistant header above generated pipeline output."""
    st.markdown(
        f"""
        <div class="ac-assistant-head">
          <span class="ac-assistant-avatar">{_SPARKLE_SVG}</span>
          <span class="ac-assistant-label">Content Studio</span>
          <span class="ac-assistant-meta">{html.escape(model_name)} · {html.escape(run_id)}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def compute_agent_statuses(
    core: dict[str, Any] | None,
    *,
    active_node: str = "",
    extensions: dict[str, Any] | None = None,
    failed_agent: str = "",
) -> dict[str, str]:
    """Derive status (`idle`, `working`, `waiting`, `done`, `failed`) for all 15 agents."""
    statuses = {aid: "idle" for aid, *_ in CORE_AGENTS + EXTENSION_AGENTS}
    if core:
        stage = core.get("checkpoint_stage", "")
        done_map = {
            "manager": bool(core.get("manager_plan")),
            "researcher": bool(core.get("research_notes")),
            "strategist": bool(core.get("strategy_outline")),
            "writer": bool(core.get("draft_content")),
            "editor": bool(core.get("fact_check_report")),
            "reviewer": bool(core.get("reviewer_result")),
            "designer": bool(core.get("designer_output")),
            "publisher": bool(core.get("publisher_output")),
        }
        for aid, is_done in done_map.items():
            if is_done:
                statuses[aid] = "done"
        if stage == "awaiting_topic_approval":
            statuses["manager"] = "waiting"
        elif stage == "awaiting_final_approval":
            statuses["publisher"] = "waiting"
        elif stage == "verification_failed":
            statuses["publisher"] = "failed"

    ext = extensions or {}
    ext_key_map = {
        "repurpose": "repurpose",
        "localization": "localization",
        "brand_deal": "brand_deal",
        "scheduler": "scheduler",
        "comment": "comments",
        "analytics": "analytics",
        "storyboard": "storyboard",
    }
    for aid, skey in ext_key_map.items():
        if ext.get(skey):
            statuses[aid] = "done"

    if active_node in statuses:
        statuses[active_node] = "working"
    if failed_agent in statuses:
        statuses[failed_agent] = "failed"
    return statuses


def render_team_rail(statuses: dict[str, str]) -> None:
    """Render the Left Rail ('Your Team') showing all 15 agents as compact status cards."""
    st.markdown('<div class="ac-panel-header">Your Team · Core (8)</div>', unsafe_allow_html=True)
    parts: list[str] = []
    for group_idx, group in enumerate((CORE_AGENTS, EXTENSION_AGENTS)):
        if group_idx == 1:
            parts.append('<div class="ac-panel-header" style="margin-top:14px;">Extensions (7)</div>')
        for aid, icon, label, role in group:
            status = statuses.get(aid, "idle")
            card_cls = "is-working" if status == "working" else ("is-waiting" if status == "waiting" else "")
            status_label = "waiting for you" if status == "waiting" else status
            parts.append(
                f'<div class="ac-agent-card {card_cls}">'
                f'  <div class="ac-agent-left">'
                f'    <span class="ac-agent-icon">{icon}</span>'
                f'    <div style="min-width:0;">'
                f'      <div class="ac-agent-name">{html.escape(label)}</div>'
                f'      <div class="ac-agent-role">{html.escape(role)}</div>'
                f'    </div>'
                f'  </div>'
                f'  <span class="ac-dot ac-dot-{status}" title="{status_label}"></span>'
                f'</div>'
            )
    st.markdown("\n".join(parts), unsafe_allow_html=True)


def render_score_ring(score: int, rubric: dict[str, Any], score_history: list[int]) -> None:
    """Render an SVG circular reviewer score ring with the 5 rubric sub-score bars."""
    pct = max(0, min(100, int(score * 10)))
    radius = 38
    circ = 2 * 3.14159 * radius
    offset = circ * (1 - pct / 100.0)
    ring_color = "var(--ac-success)" if score >= 8 else ("var(--ac-warning)" if score >= 6 else "var(--ac-danger)")
    loop_str = " → ".join(f"Round {i + 1}: {s}/10" for i, s in enumerate(score_history)) or f"{score}/10"

    bars_html: list[str] = []
    for k, val in (rubric or {}).items():
        label = html.escape(k.replace("_", " ").title())
        v = max(0, min(10, int(val)))
        bars_html.append(
            f'<div style="margin-bottom:6px;">'
            f'  <div style="display:flex;justify-content:space-between;font-size:0.74rem;margin-bottom:2px;">'
            f'    <span>{label}</span><span class="ac-mono">{v}/10</span>'
            f'  </div>'
            f'  <div style="height:6px;border-radius:999px;background:var(--ac-surface-alt);overflow:hidden;">'
            f'    <div style="width:{v * 10}%;height:100%;background:var(--ac-primary);border-radius:999px;"></div>'
            f'  </div>'
            f'</div>'
        )

    st.markdown(
        f"""
        <div class="ac-card">
          <div style="display:flex;align-items:center;gap:18px;flex-wrap:wrap;">
            <div style="position:relative;width:96px;height:96px;flex-shrink:0;">
              <svg width="96" height="96" viewBox="0 0 96 96">
                <circle cx="48" cy="48" r="{radius}" fill="none" stroke="var(--ac-surface-alt)" stroke-width="8"/>
                <circle cx="48" cy="48" r="{radius}" fill="none" stroke="{ring_color}" stroke-width="8"
                        stroke-linecap="round" stroke-dasharray="{circ:.1f}" stroke-dashoffset="{offset:.1f}"
                        transform="rotate(-90 48 48)"/>
              </svg>
              <div style="position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;">
                <span class="ac-mono" style="font-size:1.2rem;font-weight:700;">{score}/10</span>
                <span style="font-size:0.65rem;color:var(--ac-muted);">REVIEWER</span>
              </div>
            </div>
            <div style="flex:1;min-width:190px;">
              <div class="ac-mono" style="font-size:0.74rem;color:var(--ac-secondary);margin-bottom:8px;">{html.escape(loop_str)}</div>
              {''.join(bars_html)}
            </div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_source_cards(facts: list[dict[str, Any]], verifications: list[dict[str, Any]]) -> None:
    """Render Source Cards showing fact_id, claim, URL, and verified/unverified/mock badge."""
    ver_by_id = {v.get("matched_fact_id"): v for v in (verifications or []) if v.get("matched_fact_id")}
    if not facts:
        render_empty_state("No research facts yet", "Run the pipeline to gather verified claims and source URLs.")
        return

    for fact in facts:
        fid = str(fact.get("fact_id", ""))
        claim = html.escape(str(fact.get("claim", "")))
        title = html.escape(str(fact.get("source_title", "Source")))
        url = str(fact.get("source_url", "")).strip()
        ver = ver_by_id.get(fid, {})
        status = ver.get("status", "mock_skipped" if "example.org" in url else "unverified")
        if status == "verified":
            pill = '<span class="ac-pill-ok">VERIFIED</span>'
        elif status == "mock_skipped":
            pill = '<span class="ac-pill-warn">MOCK · URL SKIPPED</span>'
        else:
            pill = '<span class="ac-pill-err">UNVERIFIED</span>'

        url_html = (
            f'<a href="{html.escape(url)}" target="_blank" style="color:var(--ac-secondary);font-size:0.74rem;word-break:break-all;">{html.escape(url)}</a>'
            if url.startswith(("http://", "https://"))
            else f'<span class="ac-mono" style="color:var(--ac-muted);font-size:0.74rem;">{html.escape(url or "internal://rag")}</span>'
        )
        note = html.escape(str(ver.get("note", "")))
        note_html = f'<div style="font-size:0.72rem;color:var(--ac-muted);margin-top:4px;">{note}</div>' if note else ""

        st.markdown(
            f"""
            <div class="ac-source-card">
              <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
                <span class="ac-mono" style="font-size:0.75rem;color:var(--ac-primary);font-weight:600;">[{html.escape(fid)}] {title}</span>
                {pill}
              </div>
              <div style="font-size:0.86rem;line-height:1.45;margin-bottom:6px;">{claim}</div>
              {url_html}
              {note_html}
            </div>
            """,
            unsafe_allow_html=True,
        )


def render_live_trace(core: dict[str, Any] | None) -> None:
    """Render the Right Panel ('Live Trace') vertical timeline with duration, tokens, cost, retries."""
    st.markdown('<div class="ac-panel-header">Live Trace</div>', unsafe_allow_html=True)
    if not core:
        render_empty_state("Waiting for run", "Submit a brief in the workspace to trace agent steps, latency, and tokens.")
        return

    scores = core.get("score_history") or []
    if scores:
        loop_text = " → ".join(f"Round {i + 1}: {s}/10" for i, s in enumerate(scores))
        st.markdown(f'<div class="ac-loop-pill">🔁 Review Loop: {html.escape(loop_text)}</div>', unsafe_allow_html=True)

    telemetry = core.get("agent_telemetry") or []
    if not telemetry:
        st.caption("Ideation active — trace timeline populates as each node finishes.")
        return

    nodes_html: list[str] = ['<div class="ac-timeline">']
    for item in telemetry:
        agent = html.escape(str(item.get("agent", "")).title())
        rnd = int(item.get("round_number", 1))
        lat = float(item.get("latency_ms", 0.0))
        tok = int(item.get("tokens", 0))
        cost = float(item.get("estimated_cost_usd", 0.0))
        retries = int(item.get("retries", 0))
        model = html.escape(str(item.get("model", "")))
        nodes_html.append(
            f'<div class="ac-trace-item">'
            f'  <div class="ac-trace-head">'
            f'    <span>{agent} <span class="ac-mono" style="font-size:0.70rem;color:var(--ac-muted);">R{rnd}</span></span>'
            f'    <span class="ac-mono" style="font-size:0.72rem;color:var(--ac-secondary);">{lat:.0f} ms</span>'
            f'  </div>'
            f'  <div class="ac-trace-meta">{model} · {tok:,} tok · ${cost:.5f} · retries: {retries}</div>'
            f'</div>'
        )
    nodes_html.append("</div>")
    st.markdown("\n".join(nodes_html), unsafe_allow_html=True)

    total_tok = int(core.get("tokens_used", 0))
    budget = int(core.get("token_budget", 120000))
    st.caption(f"Run `{core.get('run_id', '')}` · {total_tok:,} / {budget:,} tokens")


def copyable_text_block(label: str, text: str, language: str | None = None) -> None:
    """Render a labeled text block with Streamlit's built-in 1-click copy icon."""
    st.markdown(f"**{label}**")
    st.code(text or "", language=language)


def render_empty_state(title: str, subtitle: str) -> None:
    """Render a calm dashed empty-state card."""
    st.markdown(
        f'<div class="ac-empty"><div style="font-weight:600;color:var(--ac-text);margin-bottom:4px;">'
        f'{html.escape(title)}</div><div style="font-size:0.82rem;">{html.escape(subtitle)}</div></div>',
        unsafe_allow_html=True,
    )


def render_loading_skeleton(rows: int = 3) -> None:
    """Render lightweight loading skeleton bars."""
    bars = "".join('<div class="ac-skeleton"></div>' for _ in range(rows))
    st.markdown(f'<div class="ac-card">{bars}</div>', unsafe_allow_html=True)


def show_friendly_error(context: str, exc: Exception) -> None:
    """Show a user-friendly error message without leaking raw Python stack traces."""
    st.error(f"{context}: {type(exc).__name__} — please verify your settings or retry in Demo mode.")
