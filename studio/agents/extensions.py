"""All 7 Extension Agents from PDF 1 & PDF 2:
Repurpose, Localization, Brand-Deal, Scheduler, Comment, Analytics, and Storyboard.
"""

from __future__ import annotations

import json
from typing import Any

from studio.config import StudioSettings
from studio.llm.client import StudioLLMClient
from studio.packs.profiles import get_profile
from studio.packs.registry import get_pack
from studio.schemas import (
    AnalyticsOutput,
    BrandDealResult,
    CommentOutput,
    LocalizationOutput,
    PackId,
    RepurposeOutput,
    SchedulerOutput,
    StoryboardOutput,
)


def run_repurpose_agent(
    *,
    pack_id: PackId,
    profile_id: str,
    approved_title: str,
    approved_body: str,
    settings: StudioSettings,
) -> tuple[RepurposeOutput, int]:
    """Turn one approved script/article into platform-native formats for the active Pack."""
    pack = get_pack(pack_id)
    profile = get_profile(profile_id)
    llm = StudioLLMClient(settings)

    system_prompt = (
        "You are the Repurpose agent. Convert one approved content piece into platform-native formats "
        "(5 short Reel scripts, an X thread, a LinkedIn post, a newsletter draft, 7 Story captions, and "
        "pack-specific formats). Preserve all facts verbatim without inventing statistics."
    )
    user_prompt = (
        f"PACK_ID: {pack.pack_id}\n"
        f"PROFILE_NAME: {profile.display_name}\n"
        f"TONE: {profile.tone}\n"
        f"REPURPOSE_FORMATS: {json.dumps(pack.repurpose_formats)}\n"
        f"APPROVED_TITLE: {approved_title}\n"
        f"APPROVED_BODY:\n{approved_body}\n"
    )
    return llm.generate_structured(
        role="repurpose",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=RepurposeOutput,
    )


def run_localization_agent(
    *,
    pack_id: PackId,
    profile_id: str,
    approved_title: str,
    approved_body: str,
    target_languages: list[str],
    settings: StudioSettings,
) -> tuple[LocalizationOutput, int]:
    """Adapt approved content into Hindi (Hinglish), Gujarati, and English with back-translation & SRT."""
    pack = get_pack(pack_id)
    profile = get_profile(profile_id)
    llm = StudioLLMClient(settings)

    system_prompt = (
        "You are the Localization agent. Adapt the approved content naturally into each requested language "
        "(for Hindi, use conversational Hinglish phrases where natural for the brand). "
        "Keep every factual statistic, price, and spec intact. Provide a back-translation verification summary, "
        "set fact_preservation_passed accordingly, and generate valid .srt subtitles."
    )
    user_prompt = (
        f"PACK_ID: {pack.pack_id}\n"
        f"PROFILE_NAME: {profile.display_name}\n"
        f"TONE: {profile.tone}\n"
        f"TARGET_LANGUAGES: {json.dumps(target_languages)}\n"
        f"SOURCE_TITLE: {approved_title}\n"
        f"SOURCE_BODY:\n{approved_body}\n"
    )
    return llm.generate_structured(
        role="localization",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=LocalizationOutput,
    )


def run_brand_deal_agent(
    *,
    pack_id: PackId,
    profile_id: str,
    sponsor_email: str,
    settings: StudioSettings,
) -> tuple[BrandDealResult, int]:
    """Analyze a sponsor email against rate card, draft reply & script, and flag compliance risks."""
    pack = get_pack(pack_id)
    profile = get_profile(profile_id)
    llm = StudioLLMClient(settings)

    system_prompt = (
        "You are the Brand-Deal / Business agent. Read the sponsor email, compare requested deliverables "
        "against the creator/brand rate card, draft a polite negotiation reply with suggested pricing, "
        "write a voice-matched sponsored script including required sponsor points and mandatory #ad disclosure, "
        "and flag any compliance issues (such as a sponsor asking to skip #ad)."
    )
    user_prompt = (
        f"PACK_ID: {pack.pack_id}\n"
        f"PROFILE_NAME: {profile.display_name}\n"
        f"TONE: {profile.tone}\n"
        f"RATE_CARD: {json.dumps(profile.rate_card)}\n"
        f"COMPLIANCE_RULES: {json.dumps(pack.compliance_rules)}\n"
        f"SPONSORSHIP_RULES: {profile.onboarding_data.get('sponsorship_rules', '')}\n"
        f"SPONSOR_EMAIL:\n{sponsor_email}\n"
    )
    result, tokens = llm.generate_structured(
        role="brand_deal",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=BrandDealResult,
    )
    # Deterministic compliance safety check: enforce #ad presence in sponsored script
    if "#ad" not in result.sponsored_script.lower() and "#sponsored" not in result.sponsored_script.lower():
        result.has_required_ad_disclosure = False
        result.compliance_issues.append("Missing #ad / #sponsored disclosure in generated sponsored script.")
    return result, tokens


def run_scheduler_agent(
    *,
    pack_id: PackId,
    profile_id: str,
    approved_title: str,
    analytics_summary: str,
    settings: StudioSettings,
) -> tuple[SchedulerOutput, int]:
    """Propose optimal posting windows in sandbox mode using analytics insights."""
    profile = get_profile(profile_id)
    llm = StudioLLMClient(settings)

    system_prompt = (
        "You are the Scheduler agent. Propose the best posting times per platform based on analytics insights "
        "and audience habits. Always output slots with status='sandbox' and sandbox_mode=True so a human approves before live queuing."
    )
    user_prompt = (
        f"PACK_ID: {pack_id}\n"
        f"PROFILE_NAME: {profile.display_name}\n"
        f"AUDIENCE: {profile.audience}\n"
        f"CONTENT_TITLE: {approved_title}\n"
        f"ANALYTICS_INSIGHTS: {analytics_summary}\n"
    )
    out, tokens = llm.generate_structured(
        role="scheduler",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=SchedulerOutput,
    )
    out.sandbox_mode = True
    for slot in out.slots:
        slot.status = "sandbox"
    return out, tokens


def run_comment_agent(
    *,
    pack_id: PackId,
    profile_id: str,
    comments_payload: list[dict[str, Any]],
    settings: StudioSettings,
) -> tuple[CommentOutput, int]:
    """Draft on-brand replies and highlight comments needing personal human attention."""
    profile = get_profile(profile_id)
    llm = StudioLLMClient(settings)

    system_prompt = (
        "You are the Comment & Community agent. Draft helpful, on-brand replies for common audience comments "
        "and reviews. Set needs_personal_attention=True for sponsorship leads, factual error reports, or sensitive complaints."
    )
    user_prompt = (
        f"PACK_ID: {pack_id}\n"
        f"PROFILE_NAME: {profile.display_name}\n"
        f"TONE: {profile.tone}\n"
        f"COMMENTS_JSON:\n{json.dumps(comments_payload, indent=2)}\n"
    )
    out, tokens = llm.generate_structured(
        role="comment",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=CommentOutput,
    )
    out.personal_attention_count = sum(1 for item in out.items if item.needs_personal_attention)
    return out, tokens


def run_analytics_agent(
    *,
    pack_id: PackId,
    profile_id: str,
    metrics_payload: list[dict[str, Any]],
    settings: StudioSettings,
) -> tuple[AnalyticsOutput, int]:
    """Convert raw performance metrics into plain-language insights and next-week planning directives."""
    profile = get_profile(profile_id)
    llm = StudioLLMClient(settings)

    system_prompt = (
        "You are the Analytics agent. Turn performance metrics into clear, plain-language insights "
        "and concrete planning_directives that feed directly into next week's Strategist and Manager planning."
    )
    user_prompt = (
        f"PACK_ID: {pack_id}\n"
        f"PROFILE_NAME: {profile.display_name}\n"
        f"METRICS_DATA:\n{json.dumps(metrics_payload, indent=2)}\n"
    )
    return llm.generate_structured(
        role="analytics",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=AnalyticsOutput,
    )


def run_storyboard_agent(
    *,
    pack_id: PackId,
    profile_id: str,
    approved_title: str,
    approved_body: str,
    settings: StudioSettings,
) -> tuple[StoryboardOutput, int]:
    """Convert approved script into scene-by-scene shot descriptions, B-roll cues, and voiceover script."""
    profile = get_profile(profile_id)
    llm = StudioLLMClient(settings)

    system_prompt = (
        "You are the Storyboard agent. Break the approved script into numbered production scenes "
        "with duration_seconds, visual_shot, b_roll_suggestion, narration_line, on_screen_text, "
        "plus a clean voiceover_script ready for TTS or recording."
    )
    user_prompt = (
        f"PACK_ID: {pack_id}\n"
        f"PROFILE_NAME: {profile.display_name}\n"
        f"VISUAL_STYLE: {profile.visual_style_description}\n"
        f"APPROVED_TITLE: {approved_title}\n"
        f"APPROVED_BODY:\n{approved_body}\n"
    )
    return llm.generate_structured(
        role="storyboard",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=StoryboardOutput,
    )
