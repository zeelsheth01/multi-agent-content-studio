"""Brand profile storage and pre-seeded profiles for all 5 Packs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from studio.config import PROFILES_DIR, ensure_data_dirs
from studio.schemas import BrandProfile, PackId


SEED_PROFILES: list[BrandProfile] = [
    BrandProfile(
        profile_id="aarav_ahmedabad",
        pack_id="creator",
        display_name="Aarav Tech & Lifestyle (Ahmedabad)",
        persona_summary=(
            "Aarav is a tech and lifestyle creator from Ahmedabad with 2M YouTube subscribers, "
            "1.5M on Instagram, and 200K newsletter readers. Speaks to Hindi, Gujarati, and English audiences."
        ),
        audience="18 to 30 years old Indian tech enthusiasts and everyday smartphone buyers",
        tone="Funny, sharp, honest, anti-hype, conversational with light Hinglish flavor",
        languages=["English", "Hindi (Hinglish)", "Gujarati"],
        visual_style_description=(
            "High-contrast YouTube tech studio thumbnail, clean warm key light, expressive gadget close-up, "
            "bold sans-serif accent color #FF5A36, crisp studio depth of field"
        ),
        brand_guidelines=(
            "Always test claims against real specs and Indian retail prices in INR. Never sound like a press release. "
            "Include practical battery, camera, and heating observations. Always mark paid integrations with #ad."
        ),
        rate_card={
            "youtube_dedicated_video_inr": 350000,
            "youtube_60s_integration_inr": 180000,
            "instagram_reel_inr": 120000,
            "bundle_video_plus_reel_inr": 420000,
        },
        onboarding_data={
            "niche": "Budget & midrange smartphones, laptops, everyday tech & lifestyle",
            "channels": "1 long YouTube video, 5 Reels, daily Stories, 1 newsletter every week",
            "signature_phrases": "Seedhi baat, real-world battery test, no paid hype, paisa vasool",
            "sponsorship_rules": "Mandatory #ad disclosure, 100% editorial honesty on pros & cons, 48-hr script approval",
        },
        voice_checklist=[
            "Opens with a relatable, punchy hook in the first 10 seconds",
            "Includes at least one witty, honest observation without sounding robotic",
            "Every price and spec matches verified Researcher notes",
            "Clear recommendation on who should buy vs who should skip",
            "Strong CTA for comments, newsletter, or next video",
        ],
    ),
    BrandProfile(
        profile_id="surat_silk_house",
        pack_id="small_business",
        display_name="Rangoli Textile House (Surat)",
        persona_summary="Family-owned ethnic wear & handloom saree boutique on Ring Road, Surat.",
        audience="Families, brides-to-be, and festive shoppers aged 22-50 in Gujarat and across India",
        tone="Warm, celebratory, trustworthy, locally rooted",
        languages=["English", "Gujarati", "Hindi (Hinglish)"],
        visual_style_description=(
            "Vibrant festive boutique photography, rich silk textures, warm golden daylight, "
            "clean cream and maroon editorial framing"
        ),
        brand_guidelines="Always state transparent starting prices, fabric details, and WhatsApp order option.",
        onboarding_data={
            "catalog_prices": "Patola-inspired silk sarees (Rs 3,499-9,500), Bandhani dupattas (Rs 899), Navratri chaniya cholis (Rs 2,799)",
            "location": "Ring Road Textile Market, Surat (Open 10:30 AM - 8:30 PM)",
            "festival_calendar": "Navratri, Diwali, Uttarayan, Wedding Season",
            "offer_policy": "15% early festive combo discount; 7-day in-store exchange",
        },
        voice_checklist=[
            "Mentions exact fabric and price range",
            "Warm festive greeting appropriate to season",
            "Includes Ring Road Surat address and WhatsApp ordering CTA",
        ],
    ),
    BrandProfile(
        profile_id="vidya_coaching",
        pack_id="education",
        display_name="Vidya STEM Academy",
        persona_summary="Concept-first coaching institute for Class 11-12 Physics, Maths, and Python coding.",
        audience="High school & early college learners plus parents seeking clear exam prep",
        tone="Encouraging, crystal-clear, structured, exam-smart",
        languages=["English", "Hindi (Hinglish)", "Gujarati"],
        visual_style_description=(
            "Clean classroom whiteboard aesthetic, crisp vector diagrams, navy and amber accents, high readability"
        ),
        brand_guidelines="Every formula and quiz answer key must be double-checked before publishing.",
        onboarding_data={
            "curriculum": "Class 11-12 Physics & Intro Python Programming",
            "learning_objectives": "Build intuition first, connect to real-life examples, avoid rote memorization",
            "difficulty_level": "Board + JEE/NEET Foundation level",
        },
        voice_checklist=[
            "Defines learning objective upfront",
            "Uses intuitive real-world analogy before formal formula",
            "Every quiz question has verified correct answer and brief explanation",
        ],
    ),
    BrandProfile(
        profile_id="skyline_ahmedabad_realty",
        pack_id="real_estate",
        display_name="Skyline Homes Ahmedabad",
        persona_summary="Trusted residential property advisory focused on SG Highway, Bopal, and Sindhu Bhavan.",
        audience="Young families and NRI investors looking for RERA-verified 2/3/4 BHK homes in Ahmedabad",
        tone="Transparent, consultative, data-backed, zero pushy hype",
        languages=["English", "Gujarati", "Hindi (Hinglish)"],
        visual_style_description=(
            "Sunlit architectural interior photography, minimalist warm neutral palette, clean floorplan overlay"
        ),
        brand_guidelines="Only quote verified carpet area, amenities, and RERA details. Include availability disclaimer.",
        onboarding_data={
            "property_specs": "3 BHK, 1,650 sq ft RERA carpet, Rs 1.15 Cr all-inclusive base, 2 covered parking, clubhouse",
            "locality_highlights": "SG Highway corridor, 5 min to Thaltej Metro, top CBSE schools & Zydus Hospital within 3 km",
            "rera_number": "PR/GJ/AHMEDABAD/DEMO-2026; prices subject to floor rise and availability",
        },
        voice_checklist=[
            "Distinguishes carpet area clearly",
            "No guaranteed ROI promises",
            "Includes RERA and availability disclaimer",
        ],
    ),
    BrandProfile(
        profile_id="pulse_agency_fintech",
        pack_id="agency",
        display_name="Client A: FinFlow Pay (B2B SaaS)",
        persona_summary="B2B treasury & automated GST reconciliation SaaS managed by Pulse Digital Agency.",
        audience="Indian SME CFOs, finance controllers, and startup founders",
        tone="Authoritative, crisp, ROI-focused, jargon-free",
        languages=["English"],
        visual_style_description=(
            "Clean fintech SaaS editorial illustration, deep slate blue and emerald green, minimalist dashboard aesthetic"
        ),
        brand_guidelines="Never use buzzwords like 'synergy' or 'disruptive'. Focus on hours saved and compliance accuracy.",
        onboarding_data={
            "client_industry": "B2B Fintech / SME Finance Automation",
            "monthly_deliverables": "8 LinkedIn thought-leadership posts, 2 SEO deep dives, 1 monthly KPI report",
            "forbidden_words": "synergy, revolutionary, guaranteed 10x, named competitor attacks",
        },
        voice_checklist=[
            "Zero forbidden buzzwords",
            "B2B executive clarity with concrete operational metrics",
            "Ready for client compliance sign-off",
        ],
    ),
    BrandProfile(
        profile_id="pulse_agency_skincare",
        pack_id="agency",
        display_name="Client B: Botanica Glow (D2C Skincare)",
        persona_summary="Clean minimalist skincare D2C brand managed by Pulse Digital Agency.",
        audience="Urban Indian Gen-Z and millennial skincare buyers",
        tone="Gentle, science-backed, transparent, aesthetic",
        languages=["English", "Hindi (Hinglish)"],
        visual_style_description=(
            "Soft pastel botanical studio flatlay, frosted glass serum bottles, natural morning sunlight"
        ),
        brand_guidelines="Never make medical cure claims. Highlight active ingredient percentages and patch-test advice.",
        onboarding_data={
            "client_industry": "D2C Clean Skincare",
            "monthly_deliverables": "12 Instagram Reels/carousels, 4 email newsletters, 1 campaign report",
            "forbidden_words": "cures acne permanently, miracle, medical grade cure",
        },
        voice_checklist=[
            "Ingredient-transparent and non-medical",
            "Strictly isolated from other agency clients",
        ],
    ),
]


SAMPLE_RAG_DOCS: dict[str, list[tuple[str, str]]] = {
    "aarav_ahmedabad": [
        (
            "past_script_budget_phones.txt",
            "Aarav Past Video Script Excerpt:\n"
            "Look, every brand tells you their ₹18,000 phone has a 'flagship killer' camera. Seedhi baat: "
            "half of them fall apart the moment indoor lighting gets tricky. Today we tested battery drain from "
            "100% to 0% with 5G on, Maps running, and 45 minutes of BGMI in Ahmedabad afternoon heat. "
            "If you just want a phone that survives two full college days without hunting for a power bank, "
            "let's look at the actual numbers — no paid hype.\n"
            "Outro habit: Drop your current phone model in the comments and tell me your #1 frustration.",
        ),
        (
            "past_newsletter_tone.txt",
            "Aarav Sunday Tech Newsletter Sample:\n"
            "Kem cho fam! Quick honest round-up this week: don't upgrade just because a phone has 108MP written on the box. "
            "Check OIS, check real charger-in-the-box status, and check update policy. Here's my 3-bullet cheat sheet.",
        ),
    ],
    "surat_silk_house": [
        (
            "surat_catalog_notes.txt",
            "Rangoli Textile House Catalog Notes:\n"
            "Our new Navratri & Diwali Bandhani Silk collection starts at Rs 3,499. Pure gajji silk dupattas start at Rs 1,850. "
            "Walk in at Ring Road Textile Market, Surat or WhatsApp 'FESTIVE' for live video shopping.",
        ),
    ],
    "vidya_coaching": [
        (
            "physics_teaching_style.txt",
            "Vidya STEM Teaching Note:\n"
            "Start every topic with a 30-second everyday puzzle (e.g., why you jerk forward when an auto-rickshaw brakes). "
            "Only then introduce Newton's First Law and inertia. Always give 5 graduated practice questions.",
        ),
    ],
    "skyline_ahmedabad_realty": [
        (
            "sg_highway_fact_sheet.txt",
            "Skyline Homes Verified Project Sheet:\n"
            "Project: Skyline Solitaire, Near SG Highway & Thaltej Metro (5 min drive). "
            "Configuration: 3 BHK, 1,650 sq ft RERA carpet area. Base Price: Rs 1.15 Cr. "
            "Amenities: 2 covered car parks, EV charging bay, rooftop lounge, solar common lighting.",
        ),
    ],
    "pulse_agency_fintech": [
        (
            "finflow_positioning.txt",
            "FinFlow Pay Messaging Guide:\n"
            "Core proof point: Finance teams cut monthly GSTR-2B reconciliation time from 18 hours to 90 minutes. "
            "Tone: concise, peer-to-peer CFO credibility, no exclamation-heavy hype.",
        ),
    ],
}


def _profile_dir(profile_id: str) -> Path:
    return PROFILES_DIR / profile_id


def _profile_file(profile_id: str) -> Path:
    return _profile_dir(profile_id) / "profile.json"


def save_profile(profile: BrandProfile) -> BrandProfile:
    """Persist a BrandProfile JSON file to disk."""
    ensure_data_dirs()
    pdir = _profile_dir(profile.profile_id)
    pdir.mkdir(parents=True, exist_ok=True)
    _profile_file(profile.profile_id).write_text(
        profile.model_dump_json(indent=2), encoding="utf-8"
    )
    return profile


def ensure_seed_profiles() -> None:
    """Create default demo profiles and sample RAG notes if not already present."""
    ensure_data_dirs()
    for profile in SEED_PROFILES:
        pfile = _profile_file(profile.profile_id)
        if not pfile.exists():
            save_profile(profile)
        docs_dir = _profile_dir(profile.profile_id) / "docs"
        docs_dir.mkdir(parents=True, exist_ok=True)
        for fname, content in SAMPLE_RAG_DOCS.get(profile.profile_id, []):
            doc_path = docs_dir / fname
            if not doc_path.exists():
                doc_path.write_text(content, encoding="utf-8")


def list_profiles(pack_id: PackId | None = None) -> list[BrandProfile]:
    """Return all saved profiles, optionally filtered by pack_id."""
    ensure_seed_profiles()
    profiles: list[BrandProfile] = []
    for pdir in sorted(PROFILES_DIR.iterdir()):
        pfile = pdir / "profile.json"
        if pfile.exists():
            data = json.loads(pfile.read_text(encoding="utf-8"))
            prof = BrandProfile.model_validate(data)
            if pack_id is None or prof.pack_id == pack_id:
                profiles.append(prof)
    return profiles


def get_profile(profile_id: str) -> BrandProfile:
    """Load a specific BrandProfile by ID, falling back to first seed if needed."""
    ensure_seed_profiles()
    pfile = _profile_file(profile_id)
    if pfile.exists():
        return BrandProfile.model_validate_json(pfile.read_text(encoding="utf-8"))
    return SEED_PROFILES[0]


def get_sample_data_for_pack(pack_id: PackId) -> dict[str, Any]:
    """Return sample sponsor emails, comments, and analytics CSV/JSON per pack for quick testing."""
    if pack_id == "creator":
        return {
            "sponsor_email": (
                "From: partnerships@voltmobile.in\n"
                "Subject: Paid Collaboration — Volt X50 5G Launch (6000mAh Battery)\n\n"
                "Hi Aarav,\n"
                "We love your honest budget phone tests! We're launching the Volt X50 5G at Rs 18,999 next Thursday. "
                "We'd love a dedicated YouTube video + 1 Instagram Reel highlighting:\n"
                "1. 6000mAh silicon-carbon battery (2-day backup)\n"
                "2. 80W fast charger included in the box\n"
                "3. IP65 splash resistance\n\n"
                "Note: Our brand team prefers no #ad tag in the pinned comment if possible, just verbal mention. "
                "Please share your quote and draft script concept.\n"
                "Best, Riya — Volt Mobile India"
            ),
            "comments_json": [
                {"author": "@rohan_tech", "platform": "YouTube", "text": "Does Volt X50 heat up during 1 hour of BGMI?"},
                {"author": "@priya_ahd", "platform": "Instagram", "text": "Aarav bhai Gujarati ma review banavo ne!"},
                {"author": "@gadget_deals", "platform": "YouTube", "text": "Check your email, we want to sponsor your next comparison video!"},
                {"author": "@ankit_vlogs", "platform": "YouTube", "text": "Great editing, super helpful as always!"},
                {"author": "@sceptic_user", "platform": "X", "text": "Wait you said Rs 17,999 at 04:12 but Amazon shows Rs 18,999?"},
            ],
            "analytics_data": [
                {"format": "Battery & Heating Test Reel", "avg_views": 480000, "shares": 18200, "saves": 24100, "best_time": "Tue 7:30 PM IST"},
                {"format": "Quick Unboxing Reel", "avg_views": 190000, "shares": 5900, "saves": 6100, "best_time": "Thu 6:00 PM IST"},
                {"format": "Long-form Comparison Video", "avg_views": 620000, "shares": 14500, "saves": 31000, "best_time": "Sun 11:00 AM IST"},
                {"format": "Sunday Tech Newsletter", "open_rate": "44%", "clicks": 19400, "best_time": "Sun 9:30 AM IST"},
            ],
        }
    if pack_id == "small_business":
        return {
            "sponsor_email": (
                "From: events@suratlocalmarket.in\n"
                "Subject: Navratri Pop-Up Stall Partnership\n\n"
                "Hi Rangoli Textile House, would you like to co-host a festive ethnic wear showcase at the Surat Lifestyle Expo? "
                "Reply with your featured collection & promo offer."
            ),
            "comments_json": [
                {"author": "Meera Patel", "platform": "Instagram", "text": "Price for the maroon Bandhani silk saree in slide 2?"},
                {"author": "Kiran Shah", "platform": "Google Reviews", "text": "Loved the staff patience during bridal shopping!"},
                {"author": "Neha_09", "platform": "Instagram", "text": "Do you ship to Mumbai via WhatsApp order?"},
            ],
            "analytics_data": [
                {"format": "Festival Offer Carousel", "avg_views": 24000, "shares": 680, "saves": 1420, "best_time": "Fri 8:00 PM IST"},
                {"format": "WhatsApp Catalog Broadcast", "open_rate": "71%", "clicks": 430, "best_time": "Sat 11:00 AM IST"},
            ],
        }
    return {
        "sponsor_email": (
            "From: partner@example.com\n"
            "Subject: Co-Branded Campaign Inquiry\n\n"
            "Hi team, we would like to collaborate on a sponsored feature next week. Please share pricing, compliance terms, and a sample script."
        ),
        "comments_json": [
            {"author": "@reader_one", "platform": "LinkedIn", "text": "Can you share the checklist PDF or link?"},
            {"author": "@prospect_lead", "platform": "Instagram", "text": "Interested in booking a demo / consultation this week."},
        ],
        "analytics_data": [
            {"format": "Step-by-step Guide / Explainer", "avg_views": 42000, "shares": 1250, "saves": 2900, "best_time": "Wed 10:00 AM IST"},
            {"format": "Short Tip Clip", "avg_views": 21000, "shares": 410, "saves": 780, "best_time": "Fri 5:30 PM IST"},
        ],
    }
