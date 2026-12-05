"""Registry of the 5 modular Packs from PDF 3 running on one shared engine."""

from __future__ import annotations

from studio.schemas import OnboardingField, PackConfig, PackId

PACKS: dict[PackId, PackConfig] = {
    "creator": PackConfig(
        pack_id="creator",
        name="Creator Pack",
        tagline="Your ideas, your voice, 10x the output.",
        target_user="YouTubers, Instagram creators, and newsletter writers",
        onboarding_fields=[
            OnboardingField(
                key="niche",
                label="Content Niche",
                placeholder="Tech & lifestyle reviews",
            ),
            OnboardingField(
                key="channels",
                label="Primary Channels & Cadence",
                placeholder="1 YouTube video/wk, 5 Reels/wk, daily Stories, 1 newsletter/wk",
            ),
            OnboardingField(
                key="signature_phrases",
                label="Signature Phrases / Style Quirks",
                placeholder="Honest take, real-world battery test, no paid hype",
                multiline=True,
            ),
            OnboardingField(
                key="sponsorship_rules",
                label="Sponsorship & Disclosure Rules",
                placeholder="Always include #ad / #sponsored; never fake test numbers",
                multiline=True,
            ),
        ],
        default_outputs=[
            "Long-form video script",
            "5 Reel scripts",
            "X thread",
            "LinkedIn post",
            "Newsletter draft",
            "7 days of Story captions",
        ],
        repurpose_formats=[
            "5 Reel scripts",
            "X thread",
            "LinkedIn post",
            "Newsletter draft",
            "7 Story captions",
        ],
        compliance_rules=[
            "Include clear #ad or #sponsored disclosure when mentioning paid partnerships.",
            "Every benchmark, price, and spec must match verified Researcher notes.",
            "Preserve creator's human voice and personal opinion boundaries.",
        ],
        requires_strict_approval=False,
        sample_briefs=[
            "Plan this week's content. Topic area: budget smartphones under Rs 20,000. My audience is 18 to 30 years old. Tone: funny but honest.",
            "Create a content package comparing sustainable vs fast fashion gadgets and accessories for Instagram and YouTube.",
            "Create a deep-dive video script and social package on AI productivity apps that actually save time for college students.",
        ],
        writer_guidance=(
            "Write in an engaging, conversational creator voice with a strong 10-second hook, "
            "practical real-world examples, and clear timestamps or beats."
        ),
        reviewer_extra_checks=[
            "Hook grabs attention in the first 2 lines",
            "Matches creator's voice checklist and signature style",
            "Zero fabricated specs, prices, or benchmark numbers",
        ],
    ),
    "small_business": PackConfig(
        pack_id="small_business",
        name="Small Business Pack",
        tagline="Replaces a part-time social media person for local shops & cafes.",
        target_user="Retail shops, cafes, boutiques, and local businesses",
        onboarding_fields=[
            OnboardingField(
                key="catalog_prices",
                label="Top Products & Prices",
                placeholder="Handloom silk sarees (Rs 2,500-8,500), festive kurtis (Rs 1,200)",
                multiline=True,
            ),
            OnboardingField(
                key="location",
                label="City & Store Neighborhood",
                placeholder="Ring Road, Surat / Koregaon Park, Pune",
            ),
            OnboardingField(
                key="festival_calendar",
                label="Upcoming Festivals / Local Events",
                placeholder="Diwali, Navratri, Uttarayan, Wedding Season",
            ),
            OnboardingField(
                key="offer_policy",
                label="Discount & Return Policy",
                placeholder="10% early-bird festive offer; 7-day exchange",
            ),
        ],
        default_outputs=[
            "Instagram carousel & caption",
            "WhatsApp broadcast promotion",
            "Google Business Profile update",
            "Product descriptions",
        ],
        repurpose_formats=[
            "WhatsApp promotion",
            "Google Business update",
            "Product catalog copy",
            "Festival offer Story captions",
        ],
        compliance_rules=[
            "Quote only exact prices and stock offers from the business catalog.",
            "Include store location, hours, or clear order CTA.",
        ],
        requires_strict_approval=False,
        sample_briefs=[
            "Launch a Navratri & Diwali festive collection campaign for our Surat textile shop with Instagram posts, WhatsApp broadcast, and Google Business update.",
            "Promote our weekend monsoon specialty coffee and pastry combo for our Pune cafe.",
        ],
        writer_guidance=(
            "Write warm, neighborhood-friendly copy that highlights product value, pricing clarity, "
            "and easy WhatsApp/walk-in calls to action."
        ),
        reviewer_extra_checks=[
            "Prices and discounts match onboarding catalog",
            "Includes clear local CTA (visit, WhatsApp, or Google Maps)",
        ],
    ),
    "education": PackConfig(
        pack_id="education",
        name="Education Pack",
        tagline="Turn syllabus & notes into lesson plans, quizzes, and multilingual prep.",
        target_user="Teachers, course creators, coaching institutes, and schools",
        onboarding_fields=[
            OnboardingField(
                key="curriculum",
                label="Subject & Curriculum / Grade",
                placeholder="Class 12 Physics / Python Data Structures / JEE Foundation",
            ),
            OnboardingField(
                key="learning_objectives",
                label="Learning Objectives",
                placeholder="Conceptual clarity, exam-ready problem solving, common misconceptions",
                multiline=True,
            ),
            OnboardingField(
                key="difficulty_level",
                label="Student Level & Exam Pattern",
                placeholder="Beginner to intermediate; MCQs + short answer",
            ),
        ],
        default_outputs=[
            "Structured lesson plan",
            "5-question practice quiz with answer key",
            "Flashcards",
            "Course marketing post",
        ],
        repurpose_formats=[
            "Practice quiz & answer key",
            "Study flashcards",
            "Student assignment prompt",
            "Parent progress update",
        ],
        compliance_rules=[
            "Verify every formula, date, and answer key against source notes.",
            "Explain concepts clearly without assuming unverified curriculum facts.",
        ],
        requires_strict_approval=True,
        sample_briefs=[
            "Create a 45-minute lesson plan, 5-question MCQ quiz with solutions, and flashcards on Newton's Laws of Motion for Class 11 students.",
            "Turn our Python functions lecture notes into a beginner explainer script, practice assignment, and Instagram course promo.",
        ],
        writer_guidance=(
            "Use clear pedagogical structure: learning goal, intuitive analogy, step-by-step explanation, "
            "worked example, and practice questions with verified solutions."
        ),
        reviewer_extra_checks=[
            "Pedagogical clarity and accurate answer keys",
            "Age/level appropriate vocabulary",
        ],
    ),
    "real_estate": PackConfig(
        pack_id="real_estate",
        name="Real Estate Pack",
        tagline="Property listings, video tour scripts, neighborhood guides & lead follow-ups.",
        target_user="Real estate agents, brokers, and property developers",
        onboarding_fields=[
            OnboardingField(
                key="property_specs",
                label="Property Specs & Price Range",
                placeholder="3 BHK, 1,650 sq ft carpet, Rs 1.15 Cr, RERA registered",
                multiline=True,
            ),
            OnboardingField(
                key="locality_highlights",
                label="Locality & Connectivity",
                placeholder="SG Highway Ahmedabad, 5 min from metro, top schools & hospitals nearby",
                multiline=True,
            ),
            OnboardingField(
                key="rera_number",
                label="RERA / Legal Disclaimer",
                placeholder="RERA ID verified; subject to availability and standard stamp duty",
            ),
        ],
        default_outputs=[
            "Property listing description",
            "60-second property tour video script",
            "Neighborhood guide",
            "WhatsApp lead follow-up template",
        ],
        repurpose_formats=[
            "Property tour Reel script",
            "Neighborhood guide",
            "Lead follow-up message",
            "Portal listing bullets",
        ],
        compliance_rules=[
            "Do not invent carpet area, amenities, distances, or RERA registration details.",
            "Include standard availability/pricing disclaimer.",
        ],
        requires_strict_approval=True,
        sample_briefs=[
            "Create a listing package, 60-second walkthrough script, neighborhood guide, and lead follow-up for a 3 BHK apartment near SG Highway, Ahmedabad.",
        ],
        writer_guidance=(
            "Highlight lifestyle benefits, verified dimensions, connectivity, and buyer trust signals "
            "without exaggerated or unverified investment guarantees."
        ),
        reviewer_extra_checks=[
            "Specs, square footage, and price match property data",
            "No guaranteed ROI claims or unverified locality claims",
        ],
    ),
    "agency": PackConfig(
        pack_id="agency",
        name="Agency Pack",
        tagline="Manage 12+ clients with isolated brand voices, calendars, and client reports.",
        target_user="Marketing agencies and freelance social media teams",
        onboarding_fields=[
            OnboardingField(
                key="client_industry",
                label="Client Industry & Positioning",
                placeholder="B2B SaaS fintech / D2C skincare",
            ),
            OnboardingField(
                key="monthly_deliverables",
                label="Monthly Retainer Deliverables",
                placeholder="12 LinkedIn posts, 4 blogs, 1 monthly KPI report",
                multiline=True,
            ),
            OnboardingField(
                key="forbidden_words",
                label="Brand Guardrails & Forbidden Phrases",
                placeholder="Avoid jargon like 'synergy'; never mention competitor X by name",
                multiline=True,
            ),
        ],
        default_outputs=[
            "Client campaign brief & hero asset",
            "Monthly content calendar outline",
            "Multi-channel social drafts",
            "Client-ready summary report",
        ],
        repurpose_formats=[
            "Monthly content calendar",
            "LinkedIn executive post",
            "X campaign thread",
            "Client KPI summary email",
        ],
        compliance_rules=[
            "Strictly isolate client voice and facts from other client profiles.",
            "Adhere to brand guardrails and forbidden-phrase constraints.",
        ],
        requires_strict_approval=True,
        sample_briefs=[
            "Draft a Q4 product launch content calendar, flagship LinkedIn thought-leadership article, and client review summary for our B2B fintech client.",
        ],
        writer_guidance=(
            "Maintain strict brand-voice fidelity for the selected client profile, include clear campaign "
            "messaging pillars, and format outputs ready for client sign-off."
        ),
        reviewer_extra_checks=[
            "Zero cross-client leakage or off-brand forbidden terms",
            "Ready for external client approval",
        ],
    ),
}


def get_pack(pack_id: PackId) -> PackConfig:
    """Return a PackConfig by ID."""
    return PACKS[pack_id]


def list_packs() -> list[PackConfig]:
    """Return all available packs in display order."""
    return list(PACKS.values())
