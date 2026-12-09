"""Pydantic schemas and LangGraph state definitions for Multi-Agent Content Studio."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal, TypedDict
from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Pack & Brand Profile Models (PDF 3: One Core Engine + Modular Packs)
# ---------------------------------------------------------------------------

PackId = Literal["creator", "small_business", "education", "real_estate", "agency"]


class OnboardingField(BaseModel):
    """Schema describing one onboarding input field for a pack."""

    key: str
    label: str
    placeholder: str = ""
    help_text: str = ""
    multiline: bool = False


class PackConfig(BaseModel):
    """Configuration defining how a Pack specializes the shared multi-agent engine."""

    pack_id: PackId
    name: str
    tagline: str
    target_user: str
    onboarding_fields: list[OnboardingField]
    default_outputs: list[str]
    repurpose_formats: list[str]
    compliance_rules: list[str]
    requires_strict_approval: bool = False
    sample_briefs: list[str]
    writer_guidance: str
    reviewer_extra_checks: list[str]


class BrandProfile(BaseModel):
    """User or client brand profile stored per pack."""

    profile_id: str
    pack_id: PackId
    display_name: str
    persona_summary: str
    audience: str
    tone: str
    languages: list[str] = Field(default_factory=lambda: ["English"])
    visual_style_description: str = (
        "Clean modern editorial graphic, high contrast, warm natural lighting, minimal text overlay"
    )
    brand_guidelines: str = ""
    rate_card: dict[str, Any] = Field(default_factory=dict)
    onboarding_data: dict[str, str] = Field(default_factory=dict)
    voice_checklist: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Core Agent Output Models (PDF 1: Core 8 Agents)
# ---------------------------------------------------------------------------

class TopicIdea(BaseModel):
    """A single content angle proposed during ideation."""

    idea_id: str
    title: str
    hook: str
    why_it_works: str
    competition_level: str = "medium"
    suggested_format: str = "long_video_and_social"


class ManagerPlan(BaseModel):
    """Orchestration plan produced by the Manager agent."""

    goal_summary: str
    target_outputs: list[str]
    tasks: list[str]
    active_extensions: list[str] = Field(default_factory=list)
    ideation_options: list[TopicIdea] = Field(default_factory=list)
    needs_human_topic_selection: bool = False


class ResearchFact(BaseModel):
    """Single traceable fact or statistic gathered by the Researcher."""

    fact_id: str
    claim: str
    source_title: str
    source_url: str = ""
    category: str = "fact"


class ResearchNotes(BaseModel):
    """Structured research dossier returned by the Researcher agent."""

    summary: str
    trends: list[str] = Field(default_factory=list)
    competitor_angles: list[str] = Field(default_factory=list)
    facts: list[ResearchFact] = Field(default_factory=list)
    rag_voice_snippets: list[str] = Field(default_factory=list)
    grounding_dropped: bool = False


class StrategyOutline(BaseModel):
    """Content strategy, keywords, and structured outline."""

    chosen_angle: str
    title: str
    tone: str
    target_audience: str
    seo_keywords: list[str] = Field(default_factory=list)
    thumbnail_concept: str = ""
    recommended_posting_time: str = ""
    outline_sections: list[str] = Field(default_factory=list)


class DraftContent(BaseModel):
    """Primary written draft produced by the Writer agent."""

    title: str
    format_name: str
    body: str
    social_caption: str = ""
    call_to_action: str = ""
    cited_fact_ids: list[str] = Field(default_factory=list)


class ClaimVerification(BaseModel):
    """Fact-check verdict for a single claim in the draft."""

    claim: str
    status: Literal["verified", "unverified", "corrected", "mock_skipped"]
    matched_fact_id: str = ""
    source_url: str = ""
    http_status: int | None = None
    fuzzy_score: float = 0.0
    note: str = ""


class FactCheckReport(BaseModel):
    """Editor's edits and claim-verification report."""

    edited_title: str
    edited_body: str
    edited_caption: str = ""
    edited_cta: str = ""
    changes_made: list[str] = Field(default_factory=list)
    verifications: list[ClaimVerification] = Field(default_factory=list)
    flagged_issues: list[str] = Field(default_factory=list)
    traceable_fact_ratio: float = 1.0
    verification_mode: str = "deterministic_url_check"


class VisualAssetSpec(BaseModel):
    """Single image/layout specification produced by the Designer agent."""

    asset_id: str
    purpose: str
    layout_suggestion: str
    image_prompt: str
    alt_text: str = ""
    generated_image_path: str = ""


class DesignerOutput(BaseModel):
    """Collection of visual specs and optional generated images."""

    fixed_style_prefix: str
    assets: list[VisualAssetSpec] = Field(default_factory=list)


class ReviewerRubric(BaseModel):
    """Per-dimension scores (1-10) from the Reviewer (Critic) agent."""

    accuracy: int = Field(ge=1, le=10)
    clarity: int = Field(ge=1, le=10)
    tone_match: int = Field(ge=1, le=10)
    originality: int = Field(ge=1, le=10)
    cta_strength: int = Field(ge=1, le=10)


class ReviewerResult(BaseModel):
    """Structured JSON verdict matching PDF 1 Section 7 rubric."""

    score: int = Field(ge=1, le=10)
    rubric: ReviewerRubric
    issues: list[str] = Field(default_factory=list)
    instructions: str = ""
    compliance_passed: bool = True
    compliance_warnings: list[str] = Field(default_factory=list)
    verification_gate_passed: bool = True
    approved: bool = False


class PublisherOutput(BaseModel):
    """Formatted publishable package metadata and export paths."""

    markdown_bundle: str
    wordpress_html: str
    export_dir: str = ""
    zip_path: str = ""
    ready_for_publish: bool = False
    verification_gate_blocked: bool = False
    blocked_reason: str = ""


# ---------------------------------------------------------------------------
# Extension Agent Output Models (PDF 1 + PDF 2: 7 Extension Agents)
# ---------------------------------------------------------------------------

class RepurposeOutput(BaseModel):
    """Multi-platform repurposed outputs from one approved piece."""

    reel_scripts: list[str] = Field(default_factory=list)
    x_thread: list[str] = Field(default_factory=list)
    linkedin_post: str = ""
    newsletter_draft: str = ""
    story_captions: list[str] = Field(default_factory=list)
    pack_specific_assets: dict[str, str] = Field(default_factory=dict)


class LocalizedVariant(BaseModel):
    """Localized script/copy, back-translation verification, and SRT subtitles."""

    language: str
    adapted_title: str
    adapted_body: str
    cultural_notes: list[str] = Field(default_factory=list)
    back_translation_summary: str = ""
    fact_preservation_passed: bool = True
    srt_subtitles: str = ""


class LocalizationOutput(BaseModel):
    """All requested regional-language adaptations."""

    variants: list[LocalizedVariant] = Field(default_factory=list)


class BrandDealResult(BaseModel):
    """Brand-deal evaluation, reply draft, sponsored script, and compliance check."""

    sponsor_name: str
    deliverables_requested: list[str] = Field(default_factory=list)
    suggested_price: str
    pricing_rationale: str
    negotiation_reply_email: str
    sponsored_script: str
    compliance_issues: list[str] = Field(default_factory=list)
    has_required_ad_disclosure: bool = False


class ScheduledSlot(BaseModel):
    """Proposed calendar item in sandbox or queued state."""

    platform: str
    title: str
    recommended_datetime: str
    rationale: str
    status: Literal["sandbox", "approved_queue"] = "sandbox"


class SchedulerOutput(BaseModel):
    """Recommended schedule across platforms."""

    sandbox_mode: bool = True
    slots: list[ScheduledSlot] = Field(default_factory=list)


class CommentReplyItem(BaseModel):
    """Drafted reply and escalation flag for an audience comment or review."""

    author: str
    platform: str
    comment_text: str
    sentiment: Literal["positive", "question", "negative", "business_lead"]
    draft_reply: str
    needs_personal_attention: bool = False
    escalation_reason: str = ""


class CommentOutput(BaseModel):
    """Processed comment batch with personal-attention highlights."""

    items: list[CommentReplyItem] = Field(default_factory=list)
    personal_attention_count: int = 0


class AnalyticsInsight(BaseModel):
    """Single actionable finding derived from performance metrics."""

    finding: str
    evidence: str
    next_week_recommendation: str


class AnalyticsOutput(BaseModel):
    """Plain-language analytics digest fed back into next week's planning."""

    summary: str
    top_performing_format: str
    insights: list[AnalyticsInsight] = Field(default_factory=list)
    planning_directives: list[str] = Field(default_factory=list)


class StoryboardScene(BaseModel):
    """Single scene in a video storyboard."""

    scene_number: int
    duration_seconds: int
    visual_shot: str
    b_roll_suggestion: str
    narration_line: str
    on_screen_text: str = ""


class StoryboardOutput(BaseModel):
    """Complete scene-by-scene storyboard and TTS voiceover script."""

    scenes: list[StoryboardScene] = Field(default_factory=list)
    voiceover_script: str = ""


# ---------------------------------------------------------------------------
# Metrics & Audit Models (PDF 1 Section 9 & PDF 3 Enterprise/Trust)
# ---------------------------------------------------------------------------

class AgentCallTelemetry(BaseModel):
    """Per-agent execution telemetry recorded for observability."""

    agent: str
    model: str
    tokens: int
    latency_ms: float
    retries: int = 0
    estimated_cost_usd: float = 0.0
    mode: Literal["gemini", "mock"] = "mock"
    round_number: int = 1


class RunMetric(BaseModel):
    """Tracked performance, quality, and cost metrics for one studio run."""

    run_id: str
    timestamp: str = Field(default_factory=utc_now_iso)
    pack_id: str
    profile_id: str
    brief: str
    mode: Literal["gemini", "demo", "MOCK"]
    is_mock: bool = False
    revision_rounds: int
    initial_score: int
    final_score: int
    traceable_fact_ratio: float
    estimated_tokens: int
    estimated_cost_usd: float
    duration_seconds: float
    human_rating: int | None = None
    human_approved: bool = False
    agent_telemetry: list[AgentCallTelemetry] = Field(default_factory=list)


class AuditEntry(BaseModel):
    """Immutable audit log event for human approvals and compliance actions."""

    timestamp: str = Field(default_factory=utc_now_iso)
    run_id: str
    pack_id: str
    profile_id: str
    actor: str
    action: str
    details: str
    mode: str = "MOCK"


# ---------------------------------------------------------------------------
# LangGraph Shared State (PDF 1 Phase 4: Shared Memory)
# ---------------------------------------------------------------------------

class StudioState(TypedDict, total=False):
    """Shared state passed across all LangGraph core agent nodes."""

    run_id: str
    brief: str
    pack_id: PackId
    profile_id: str
    selected_idea_id: str
    analytics_context: list[str]
    require_human_checkpoints: bool
    checkpoint_stage: str  # "", "awaiting_topic_approval", "awaiting_final_approval", "completed"

    # Settings & budgets
    max_revisions: int
    pass_threshold: int
    token_budget: int
    tokens_used: int
    revision_round: int
    grounding_dropped: bool
    score_history: list[int]
    agent_logs: list[str]
    agent_telemetry: list[dict[str, Any]]

    # Core agent artifacts (stored as dicts for clean LangGraph serialization)
    manager_plan: dict[str, Any]
    research_notes: dict[str, Any]
    strategy_outline: dict[str, Any]
    draft_content: dict[str, Any]
    fact_check_report: dict[str, Any]
    designer_output: dict[str, Any]
    reviewer_result: dict[str, Any]
    publisher_output: dict[str, Any]
