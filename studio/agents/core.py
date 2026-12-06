"""Core 8 agents: Manager, Researcher, Strategist, Writer, Editor, Designer, Reviewer, Publisher."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from studio.config import RUNS_DIR, StudioSettings
from studio.llm.client import StudioLLMClient
from studio.packs.profiles import get_profile
from studio.packs.registry import get_pack
from studio.rag.store import ProfileRAGStore
from studio.schemas import (
    AgentCallTelemetry,
    ClaimVerification,
    DesignerOutput,
    DraftContent,
    FactCheckReport,
    ManagerPlan,
    PublisherOutput,
    ResearchNotes,
    ReviewerResult,
    StrategyOutline,
    StudioState,
)
from studio.tools.exporter import (
    export_package_bundle,
    format_markdown_bundle,
    format_wordpress_html,
)
from studio.tools.web_search import read_webpage, search_tavily, verify_citations


def _append_log(state: StudioState, message: str) -> list[str]:
    logs = list(state.get("agent_logs") or [])
    logs.append(message)
    return logs


def _record_telemetry(
    state: StudioState,
    *,
    agent: str,
    llm: Any | None,
    tokens: int,
    elapsed_ms: float,
    round_number: int = 1,
) -> list[dict[str, Any]]:
    settings = getattr(llm, "settings", None) if llm is not None else None
    if settings is None:
        settings = StudioSettings()
    if llm is None:
        model = "deterministic"
        retries = 0
        prior = state.get("agent_telemetry") or []
        if prior:
            mode = "mock" if all(item.get("mode") == "mock" for item in prior) else "gemini"
        else:
            mode = "mock" if settings.use_demo_mode() else "gemini"
        cost = 0.0
    else:
        is_demo = bool(getattr(llm, "is_demo", True))
        model = str(getattr(llm, "last_model_used", "") or ("mock" if is_demo else settings.gemini_model))
        retries = int(getattr(llm, "last_retries", 0) or 0)
        mode = "mock" if is_demo else "gemini"
        in_tok = getattr(llm, "last_input_tokens", None)
        out_tok = getattr(llm, "last_output_tokens", None)
        cost = settings.estimate_cost_usd(model, tokens, input_tokens=in_tok, output_tokens=out_tok)
    entry = AgentCallTelemetry(
        agent=agent,
        model=model,
        tokens=tokens,
        latency_ms=round(elapsed_ms, 2),
        retries=retries,
        estimated_cost_usd=cost,
        mode=mode,  # type: ignore[arg-type]
        round_number=round_number,
    )
    items = list(state.get("agent_telemetry") or [])
    items.append(entry.model_dump())
    return items


def manager_node(state: StudioState, llm: StudioLLMClient) -> dict[str, Any]:
    """Manager (Orchestrator): parses brief, builds task plan, and proposes topic ideas."""
    t0 = time.perf_counter()
    pack = get_pack(state["pack_id"])
    profile = get_profile(state["profile_id"])
    analytics_ctx = state.get("analytics_context") or []

    system_prompt = (
        "You are the Manager (Orchestrator) of a Multi-Agent Content Studio. "
        "Understand the user's brief, active pack configuration, brand profile, and any past analytics directives. "
        "Break the work into concrete tasks, decide which outputs/extensions fit best, and propose 2-3 high-impact topic ideas."
    )
    user_prompt = (
        f"PACK_ID: {pack.pack_id}\n"
        f"PACK_NAME: {pack.name}\n"
        f"PROFILE_NAME: {profile.display_name}\n"
        f"USER_BRIEF: {state['brief']}\n"
        f"AUDIENCE: {profile.audience}\n"
        f"TONE: {profile.tone}\n"
        f"DEFAULT_OUTPUTS: {', '.join(pack.default_outputs)}\n"
        f"ANALYTICS_DIRECTIVES: {json.dumps(analytics_ctx)}\n"
    )
    plan, tokens = llm.generate_structured(
        role="manager",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=ManagerPlan,
    )
    needs_pause = bool(state.get("require_human_checkpoints", True)) and not state.get("selected_idea_id")
    return {
        "manager_plan": plan.model_dump(),
        "tokens_used": int(state.get("tokens_used", 0)) + tokens,
        "checkpoint_stage": "awaiting_topic_approval" if needs_pause else "running_pipeline",
        "agent_logs": _append_log(
            state,
            f"Manager: Planned {len(plan.tasks)} tasks and proposed {len(plan.ideation_options)} topic ideas.",
        ),
        "agent_telemetry": _record_telemetry(
            state,
            agent="manager",
            llm=llm,
            tokens=tokens,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
        ),
    }


def researcher_node(state: StudioState, llm: StudioLLMClient, settings: StudioSettings) -> dict[str, Any]:
    """Researcher: gathers verified facts via RAG + web search + Gemini grounding."""
    t0 = time.perf_counter()
    pack = get_pack(state["pack_id"])
    profile = get_profile(state["profile_id"])
    plan = state.get("manager_plan") or {}
    selected_id = state.get("selected_idea_id", "")
    chosen_idea = next(
        (i for i in plan.get("ideation_options", []) if i.get("idea_id") == selected_id),
        (plan.get("ideation_options") or [{}])[0],
    )
    topic_focus = chosen_idea.get("title") or state["brief"]

    rag_store = ProfileRAGStore(profile.profile_id)
    rag_hits = rag_store.retrieve(f"{state['brief']} {topic_focus}", top_k=4, llm_client=llm)

    web_snippets: list[dict[str, str]] = []
    if settings.enable_web_search and settings.tavily_api_key and not llm.is_demo:
        web_snippets = search_tavily(topic_focus, settings.tavily_api_key, max_results=4)
        for item in web_snippets[:2]:
            if item.get("url"):
                excerpt = read_webpage(item["url"], max_chars=1200)
                if excerpt:
                    item["page_excerpt"] = excerpt

    system_prompt = (
        "You are the Researcher agent. Gather accurate, current facts, trends, statistics, and competitor angles. "
        "Assign each fact a short ID (F1, F2, F3...) with its source title and URL/reference. "
        "Include the retrieved RAG brand-voice snippets so downstream agents match the user's real voice."
    )
    user_prompt = (
        f"PACK_ID: {pack.pack_id}\n"
        f"PROFILE_NAME: {profile.display_name}\n"
        f"USER_BRIEF: {state['brief']}\n"
        f"CHOSEN_TOPIC: {topic_focus}\n"
        f"ONBOARDING_DATA: {json.dumps(profile.onboarding_data)}\n"
        f"RAG_SNIPPETS: {json.dumps(rag_hits)}\n"
        f"WEB_SEARCH_RESULTS: {json.dumps(web_snippets)}\n"
    )
    notes, tokens = llm.generate_structured(
        role="researcher",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=ResearchNotes,
        use_search=True,
    )
    if rag_hits and not notes.rag_voice_snippets:
        notes.rag_voice_snippets = [f"[{h['source']}] {h['text'][:240]}" for h in rag_hits]

    grounding_dropped = bool(getattr(llm, "last_grounding_dropped", False))
    notes.grounding_dropped = grounding_dropped
    log_msg = (
        f"Researcher: Collected {len(notes.facts)} traceable facts and {len(rag_hits)} RAG voice snippets."
    )
    if grounding_dropped:
        log_msg += " WARNING: Google Search grounding was dropped (tools + response_schema rejected)."

    return {
        "research_notes": notes.model_dump(),
        "grounding_dropped": grounding_dropped,
        "tokens_used": int(state.get("tokens_used", 0)) + tokens,
        "agent_logs": _append_log(state, log_msg),
        "agent_telemetry": _record_telemetry(
            state,
            agent="researcher",
            llm=llm,
            tokens=tokens,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
        ),
    }


def strategist_node(state: StudioState, llm: StudioLLMClient) -> dict[str, Any]:
    """Strategist: picks angle, tone, keywords, thumbnail concept, posting window, and outline."""
    t0 = time.perf_counter()
    pack = get_pack(state["pack_id"])
    profile = get_profile(state["profile_id"])
    research = state.get("research_notes") or {}
    analytics_ctx = state.get("analytics_context") or []

    system_prompt = (
        "You are the Strategist agent. Select the sharpest content angle, tone, SEO keywords, "
        "thumbnail/cover concept, optimal posting window, and a clear section-by-section outline "
        "grounded in the brand guidelines and pack goals."
    )
    user_prompt = (
        f"PACK_ID: {pack.pack_id}\n"
        f"PROFILE_NAME: {profile.display_name}\n"
        f"USER_BRIEF: {state['brief']}\n"
        f"AUDIENCE: {profile.audience}\n"
        f"BRAND_TONE: {profile.tone}\n"
        f"BRAND_GUIDELINES: {profile.brand_guidelines}\n"
        f"ANALYTICS_DIRECTIVES: {json.dumps(analytics_ctx)}\n"
        f"RESEARCH_SUMMARY: {research.get('summary', '')}\n"
        f"TRENDS: {json.dumps(research.get('trends', []))}\n"
    )
    outline, tokens = llm.generate_structured(
        role="strategist",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=StrategyOutline,
    )
    return {
        "strategy_outline": outline.model_dump(),
        "tokens_used": int(state.get("tokens_used", 0)) + tokens,
        "agent_logs": _append_log(
            state,
            f"Strategist: Defined angle '{outline.chosen_angle}' with {len(outline.outline_sections)} outline sections.",
        ),
        "agent_telemetry": _record_telemetry(
            state,
            agent="strategist",
            llm=llm,
            tokens=tokens,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
        ),
    }


def writer_node(state: StudioState, llm: StudioLLMClient) -> dict[str, Any]:
    """Writer: drafts or revises content strictly using Researcher facts and Strategist outline."""
    t0 = time.perf_counter()
    pack = get_pack(state["pack_id"])
    profile = get_profile(state["profile_id"])
    research = state.get("research_notes") or {}
    outline = state.get("strategy_outline") or {}
    reviewer = state.get("reviewer_result") or {}
    fact_report = state.get("fact_check_report") or {}
    prev_draft = state.get("draft_content") or {}
    rev_round = int(state.get("revision_round", 0))

    is_revision = rev_round > 0 and bool(reviewer or fact_report or prev_draft)
    revision_guidance = (
        " You are revising an existing edited draft: keep what already works, preserve verified "
        "fact citations, and apply the Reviewer's rewrite instructions directly to that draft "
        "instead of regenerating from scratch."
        if is_revision
        else ""
    )
    system_prompt = (
        f"You are a senior content writer for {profile.display_name} ({pack.name}). "
        "Use ONLY the facts in the research notes and onboarding data. Follow the outline exactly. "
        f"Write in this tone: {profile.tone} for audience: {profile.audience}. "
        "Cite fact IDs like [F1] inline where relevant. Do NOT invent statistics, prices, or specs. "
        f"{pack.writer_guidance}{revision_guidance}"
    )
    revision_block = ""
    if is_revision:
        prev_title = fact_report.get("edited_title") or prev_draft.get("title", "")
        prev_body = fact_report.get("edited_body") or prev_draft.get("body", "")
        prev_caption = fact_report.get("edited_caption") or prev_draft.get("social_caption", "")
        prev_cta = fact_report.get("edited_cta") or prev_draft.get("call_to_action", "")
        revision_block = (
            f"\nPREVIOUS_REVIEW_SCORE: {reviewer.get('score')}/10\n"
            f"REVIEWER_ISSUES: {json.dumps(reviewer.get('issues', []))}\n"
            f"REWRITE_INSTRUCTIONS: {reviewer.get('instructions', '')}\n"
            f"PREVIOUS_EDITED_TITLE: {prev_title}\n"
            f"PREVIOUS_EDITED_CAPTION: {prev_caption}\n"
            f"PREVIOUS_EDITED_CTA: {prev_cta}\n"
            f"--- PREVIOUS_EDITED_BODY ---\n{prev_body}\n"
            "--- END_PREVIOUS_EDITED_BODY ---\n"
            "Edit the previous draft above to resolve every Reviewer issue while preserving all factual citations.\n"
        )

    user_prompt = (
        f"PACK_ID: {pack.pack_id}\n"
        f"PROFILE_NAME: {profile.display_name}\n"
        f"USER_BRIEF: {state['brief']}\n"
        f"REVISION_ROUND: {rev_round}\n"
        f"OUTLINE: {json.dumps(outline)}\n"
        f"VERIFIED_FACTS: {json.dumps(research.get('facts', []))}\n"
        f"RAG_VOICE_SAMPLES: {json.dumps(research.get('rag_voice_snippets', []))}\n"
        f"ONBOARDING_DATA: {json.dumps(profile.onboarding_data)}\n"
        f"{revision_block}"
    )
    draft, tokens = llm.generate_structured(
        role="writer",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=DraftContent,
    )
    return {
        "draft_content": draft.model_dump(),
        "tokens_used": int(state.get("tokens_used", 0)) + tokens,
        "agent_logs": _append_log(
            state,
            f"Writer (round {rev_round + 1}): Drafted '{draft.title}' citing {len(draft.cited_fact_ids)} facts.",
        ),
        "agent_telemetry": _record_telemetry(
            state,
            agent="writer",
            llm=llm,
            tokens=tokens,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            round_number=rev_round + 1,
        ),
    }


def editor_node(
    state: StudioState,
    llm: StudioLLMClient,
    citation_fetcher: Any = None,
) -> dict[str, Any]:
    """Editor: polishes grammar/tone and verifies claims deterministically against source URLs."""
    t0 = time.perf_counter()
    pack = get_pack(state["pack_id"])
    profile = get_profile(state["profile_id"])
    research = state.get("research_notes") or {}
    draft = state.get("draft_content") or {}

    system_prompt = (
        "You are the Editor and Fact-Checker agent. Fix grammar, pacing, structure, and brand tone. "
        "Check every factual claim, price, and statistic against the verified research facts and onboarding data. "
        "Remove or flag any claim that cannot be verified."
    )
    user_prompt = (
        f"PACK_ID: {pack.pack_id}\n"
        f"PROFILE_NAME: {profile.display_name}\n"
        f"BRAND_GUIDELINES: {profile.brand_guidelines}\n"
        f"COMPLIANCE_RULES: {json.dumps(pack.compliance_rules)}\n"
        f"VERIFIED_FACTS: {json.dumps(research.get('facts', []))}\n"
        f"ONBOARDING_DATA: {json.dumps(profile.onboarding_data)}\n"
        f"DRAFT_TITLE: {draft.get('title', '')}\n"
        f"DRAFT_CAPTION: {draft.get('social_caption', '')}\n"
        f"DRAFT_CTA: {draft.get('call_to_action', '')}\n"
        f"--- DRAFT_BODY ---\n{draft.get('body', '')}\n"
    )
    report, tokens = llm.generate_structured(
        role="editor",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=FactCheckReport,
    )

    internal_corpus = "\n".join(
        [
            json.dumps(profile.onboarding_data),
            profile.brand_guidelines,
            "\n".join(research.get("rag_voice_snippets", [])),
        ]
    )
    allow_network = (not bool(getattr(llm, "is_demo", False))) or (citation_fetcher is not None)
    body_for_verification = report.edited_body or draft.get("body", "")
    raw_verifications, verified_ratio, url_issues, verification_mode = verify_citations(
        research.get("facts", []),
        cited_fact_ids=draft.get("cited_fact_ids", []),
        edited_body=body_for_verification,
        internal_corpus=internal_corpus,
        allow_network=allow_network,
        fetcher=citation_fetcher,
    )
    # Deterministic ratio and verification records replace the LLM's self-reported score
    report.traceable_fact_ratio = verified_ratio
    report.verification_mode = verification_mode
    if raw_verifications:
        report.verifications = [ClaimVerification.model_validate(v) for v in raw_verifications]
    for issue in url_issues:
        if issue not in report.flagged_issues:
            report.flagged_issues.append(issue)

    return {
        "fact_check_report": report.model_dump(),
        "tokens_used": int(state.get("tokens_used", 0)) + tokens,
        "agent_logs": _append_log(
            state,
            f"Editor: Applied {len(report.changes_made)} edits; verified traceable ratio = "
            f"{report.traceable_fact_ratio:.0%} ({verification_mode}).",
        ),
        "agent_telemetry": _record_telemetry(
            state,
            agent="editor",
            llm=llm,
            tokens=tokens,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            round_number=int(state.get("revision_round", 0)) + 1,
        ),
    }


def reviewer_node(state: StudioState, llm: StudioLLMClient) -> dict[str, Any]:
    """Reviewer (Critic): scores draft 1-10 against rubric + compliance using a separate REVIEWER_MODEL."""
    t0 = time.perf_counter()
    pack = get_pack(state["pack_id"])
    profile = get_profile(state["profile_id"])
    fact_report = state.get("fact_check_report") or {}
    rev_round = int(state.get("revision_round", 0))
    threshold = int(state.get("pass_threshold", 8))
    llm_settings = getattr(llm, "settings", None)
    reviewer_model = getattr(llm_settings, "reviewer_model", "") or None

    system_prompt = (
        "You are the Reviewer (Critic) agent acting as an LLM-as-judge. "
        "Score the edited draft from 1 to 10 on: accuracy, clarity, tone_match, originality, and cta_strength. "
        "Also verify pack compliance rules and the brand's voice checklist. "
        "List the 3 biggest problems and give specific rewrite instructions."
    )
    user_prompt = (
        f"PACK_ID: {pack.pack_id}\n"
        f"PROFILE_NAME: {profile.display_name}\n"
        f"REVISION_ROUND: {rev_round}\n"
        f"PASS_THRESHOLD: {threshold}\n"
        f"VOICE_CHECKLIST: {json.dumps(profile.voice_checklist)}\n"
        f"PACK_EXTRA_CHECKS: {json.dumps(pack.reviewer_extra_checks)}\n"
        f"COMPLIANCE_RULES: {json.dumps(pack.compliance_rules)}\n"
        f"EDITED_TITLE: {fact_report.get('edited_title', '')}\n"
        f"EDITED_BODY: {fact_report.get('edited_body', '')}\n"
        f"EDITED_CAPTION: {fact_report.get('edited_caption', '')}\n"
        f"EDITED_CTA: {fact_report.get('edited_cta', '')}\n"
        f"VERIFIED_TRACEABLE_RATIO: {fact_report.get('traceable_fact_ratio', 1.0)}\n"
        f"EDITOR_FLAGGED_ISSUES: {json.dumps(fact_report.get('flagged_issues', []))}\n"
    )
    result, tokens = llm.generate_structured(
        role="reviewer",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=ReviewerResult,
        model_override=reviewer_model,
    )
    min_ratio = float(getattr(llm_settings, "min_traceable_fact_ratio", 0.80))
    verification_mode = fact_report.get("verification_mode", "deterministic_url_check")
    fact_ratio = float(fact_report.get("traceable_fact_ratio", 0.0))
    is_mock = bool(getattr(llm, "is_demo", False)) or verification_mode == "mock_skipped"

    if is_mock:
        result.verification_gate_passed = True
        result.approved = result.score >= threshold and result.compliance_passed
    else:
        gate_passed = fact_ratio >= min_ratio
        result.verification_gate_passed = gate_passed
        if not gate_passed:
            unverified_claims = [
                f"- {v.get('claim', '')} ({v.get('note', '')})"
                for v in (fact_report.get("verifications") or [])
                if v.get("status") == "unverified"
            ]
            flagged = list(fact_report.get("flagged_issues") or [])
            details = "\n".join(unverified_claims or flagged) or "Unverified claims remain in draft."
            gate_msg = (
                f"Verification gate failed: traceable_fact_ratio {fact_ratio:.0%} < required {min_ratio:.0%}."
            )
            if gate_msg not in result.issues:
                result.issues.append(gate_msg)
            result.instructions = (
                f"{result.instructions}\n\nFIX UNVERIFIED/UNCITED CLAIMS (remove, fix, or add valid [Fx] citations):\n{details}"
            ).strip()
        result.approved = result.score >= threshold and result.compliance_passed and gate_passed

    history = list(state.get("score_history") or [])
    history.append(result.score)

    gate_note = " (MOCK: verification gate skipped)" if is_mock else (
        "" if result.verification_gate_passed else " [VERIFICATION GATE FAILED]"
    )

    return {
        "reviewer_result": result.model_dump(),
        "score_history": history,
        "revision_round": rev_round + (0 if result.approved else 1),
        "tokens_used": int(state.get("tokens_used", 0)) + tokens,
        "agent_logs": _append_log(
            state,
            f"Reviewer: Scored {result.score}/10 (threshold {threshold}/10){gate_note} -> "
            f"{'APPROVED' if result.approved else 'REVISION REQUESTED'}.",
        ),
        "agent_telemetry": _record_telemetry(
            state,
            agent="reviewer",
            llm=llm,
            tokens=tokens,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            round_number=rev_round + 1,
        ),
    }


def designer_node(state: StudioState, llm: StudioLLMClient) -> dict[str, Any]:
    """Designer: crafts consistent visual prompts using fixed brand style and optionally generates images."""
    t0 = time.perf_counter()
    pack = get_pack(state["pack_id"])
    profile = get_profile(state["profile_id"])
    strategy = state.get("strategy_outline") or {}
    fact_report = state.get("fact_check_report") or {}

    system_prompt = (
        "You are the Designer agent. Generate cohesive image prompts and layout suggestions for thumbnails "
        "and social graphics. IMPORTANT: Reuse the exact VISUAL_STYLE prefix in every image prompt so all "
        "visuals look part of one consistent brand."
    )
    user_prompt = (
        f"PACK_ID: {pack.pack_id}\n"
        f"PROFILE_NAME: {profile.display_name}\n"
        f"USER_BRIEF: {state['brief']}\n"
        f"VISUAL_STYLE: {profile.visual_style_description}\n"
        f"THUMBNAIL_CONCEPT: {strategy.get('thumbnail_concept', '')}\n"
        f"TITLE: {fact_report.get('edited_title', '')}\n"
    )
    output, tokens = llm.generate_structured(
        role="designer",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=DesignerOutput,
    )
    run_id = state.get("run_id") or "latest_run"
    for asset in output.assets:
        img_out = RUNS_DIR / run_id / f"{asset.asset_id}.png"
        saved = llm.generate_image(asset.image_prompt, img_out)
        if saved:
            asset.generated_image_path = saved

    return {
        "designer_output": output.model_dump(),
        "tokens_used": int(state.get("tokens_used", 0)) + tokens,
        "agent_logs": _append_log(
            state,
            f"Designer: Prepared {len(output.assets)} visual asset specs with consistent brand style.",
        ),
        "agent_telemetry": _record_telemetry(
            state,
            agent="designer",
            llm=llm,
            tokens=tokens,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
        ),
    }


def publisher_node(state: StudioState) -> dict[str, Any]:
    """Publisher: formats final Markdown, WordPress HTML, and local export archive."""
    t0 = time.perf_counter()
    fact_report = state.get("fact_check_report") or {}
    draft = state.get("draft_content") or {}
    title = fact_report.get("edited_title") or draft.get("title") or "Content Package"
    body = fact_report.get("edited_body") or draft.get("body") or ""
    caption = fact_report.get("edited_caption") or draft.get("social_caption") or ""
    cta = fact_report.get("edited_cta") or draft.get("call_to_action") or ""

    md_bundle = format_markdown_bundle(state)
    wp_html = format_wordpress_html(title, body, caption, cta)
    export_dir, zip_path = export_package_bundle(state)

    reviewer_res = state.get("reviewer_result") or {}
    gate_failed = reviewer_res.get("verification_gate_passed") is False
    blocked_reason = ""
    if gate_failed:
        ratio = float(fact_report.get("traceable_fact_ratio", 0.0))
        blocked_reason = (
            f"Blocked by claim-level verification gate (traceable_fact_ratio={ratio:.0%}). "
            "Resolve unverified or uncited claims before publishing."
        )

    pub = PublisherOutput(
        markdown_bundle=md_bundle,
        wordpress_html=wp_html,
        export_dir=export_dir,
        zip_path=zip_path,
        ready_for_publish=(False if gate_failed else not bool(state.get("require_human_checkpoints", True))),
        verification_gate_blocked=gate_failed,
        blocked_reason=blocked_reason,
    )
    if gate_failed:
        stage = "verification_failed"
    elif state.get("require_human_checkpoints", True):
        stage = "awaiting_final_approval"
    else:
        stage = "completed"
    return {
        "publisher_output": pub.model_dump(),
        "checkpoint_stage": stage,
        "agent_logs": _append_log(
            state,
            f"Publisher: {blocked_reason}" if gate_failed else f"Publisher: Formatted Markdown & WordPress HTML and exported bundle to {Path(export_dir).name}.",
        ),
        "agent_telemetry": _record_telemetry(
            state,
            agent="publisher",
            llm=None,
            tokens=0,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
        ),
    }
