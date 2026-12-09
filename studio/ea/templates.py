"""Industry templates and seed company profiles for Enterprise Architect AI."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from studio.ea.schemas import AudienceMode

IndustryId = Literal[
    "ecommerce",
    "healthcare",
    "banking_payments",
    "education",
    "saas_startup",
]


class IndustryTemplate(BaseModel):
    """Configuration template tailoring prompts and compliance themes by industry."""

    industry_id: IndustryId
    name: str
    tagline: str
    typical_departments: list[str]
    compliance_themes_examples: list[str]
    compliance_notice: str = "Example compliance themes only — needs verification by an expert, not legal advice."
    sample_brief: str
    default_audience_mode: AudienceMode = "both"


class CompanyProfile(BaseModel):
    """Isolated company profile linking RAG reference notes and preferred audience depth."""

    profile_id: str
    industry_id: IndustryId
    display_name: str
    audience_mode: AudienceMode = "both"
    summary: str = ""
    reference_notes: list[tuple[str, str]] = Field(default_factory=list)


INDUSTRY_TEMPLATES: dict[IndustryId, IndustryTemplate] = {
    "ecommerce": IndustryTemplate(
        industry_id="ecommerce",
        name="E-Commerce & Retail",
        tagline="Omnichannel catalog, checkout, inventory, warehouse fulfillment, and delivery.",
        typical_departments=["Sales & Storefront", "Warehouse & Fulfillment", "Finance", "Customer Support", "Engineering"],
        compliance_themes_examples=[
            "Payment-card tokenization & scope minimization (example — needs verification)",
            "Consumer data privacy & order audit trails (example — needs verification)",
        ],
        sample_brief=(
            "E-commerce company in retail apparel, 500 employees across 5 warehouses, "
            "operations span storefront, online payments, inventory management, and delivery logistics. "
            "Currently running a legacy ERP and spreadsheets. Must meet payment-card security standards. "
            "Budget: medium ($150k/yr infra & build). Expecting 50,000 daily orders and 2x peak festive growth. "
            "Top priorities: zero overselling and fast checkout."
        ),
        default_audience_mode="both",
    ),
    "healthcare": IndustryTemplate(
        industry_id="healthcare",
        name="Healthcare & Clinical Ops",
        tagline="Patient intake, EHR/clinical workflows, scheduling, billing, and protected health data.",
        typical_departments=["Clinical Care", "Patient Scheduling", "Billing & Claims", "Compliance & Privacy", "IT"],
        compliance_themes_examples=[
            "Protected health information access audit & consent controls (example — needs verification)",
            "Encryption at rest/in transit & retention boundaries (example — needs verification)",
        ],
        sample_brief=(
            "Outpatient clinic network with 320 employees across 8 clinics. Departments include scheduling, "
            "clinical care, lab integration, and insurance billing. Existing systems are an on-prem EHR and manual spreadsheets. "
            "Strict patient health privacy and consent rules apply. Budget: constrained, 6-month timeline. "
            "Handling 120,000 patient visits/year growing 25% annually. Priority: unified patient intake and auditability."
        ),
        default_audience_mode="both",
    ),
    "banking_payments": IndustryTemplate(
        industry_id="banking_payments",
        name="Banking & Payments",
        tagline="Onboarding/KYC, ledger accounting, transaction processing, fraud monitoring, and reconciliation.",
        typical_departments=["Payments Operations", "Risk & Fraud", "Ledger & Treasury", "Compliance", "Platform Engineering"],
        compliance_themes_examples=[
            "Cardholder & ledger segregation, tamper-evident audit logs (example — needs verification)",
            "KYC/AML identity verification & regulatory reporting (example — needs verification)",
        ],
        sample_brief=(
            "B2B payment processor with 240 staff operating merchant onboarding, settlement ledger, fraud screening, and payouts. "
            "Existing stack uses monolith Java API plus PostgreSQL and manual CSV bank reconciliation. "
            "Regulated financial reporting and card security obligations apply. Budget: moderate with high reliability bar. "
            "Scale: 400,000 transactions/day targeting 3x volume in 18 months. Priority: double-entry ledger accuracy."
        ),
        default_audience_mode="software_architect",
    ),
    "education": IndustryTemplate(
        industry_id="education",
        name="Education & EdTech",
        tagline="Admissions, LMS courses, live classrooms, assessments, student analytics, and parent reporting.",
        typical_departments=["Curriculum & Faculty", "Admissions", "Student Success", "Finance", "Engineering"],
        compliance_themes_examples=[
            "Student record privacy & minor data protection (example — needs verification)",
            "Exam integrity & accessibility baselines (example — needs verification)",
        ],
        sample_brief=(
            "Online coaching and hybrid academy with 150 staff serving 60,000 active students across web and mobile. "
            "Departments: admissions, live classes, quiz assessments, and parent support. Existing tools: Moodle and Google Sheets. "
            "Student privacy protection needed. Budget: lean startup budget. "
            "Scale: 10,000 concurrent exam users at peak. Priority: reliable video classes and automated grading."
        ),
        default_audience_mode="business_owner",
    ),
    "saas_startup": IndustryTemplate(
        industry_id="saas_startup",
        name="B2B SaaS / Startup",
        tagline="Multi-tenant product core, billing/subscriptions, customer onboarding, analytics, and support.",
        typical_departments=["Product Engineering", "Sales & Onboarding", "Customer Support", "Finance", "Security"],
        compliance_themes_examples=[
            "Multi-tenant data isolation & RBAC baselines (example — needs verification)",
            "SOC-readiness audit logging & SSO integration (example — needs verification)",
        ],
        sample_brief=(
            "B2B workflow SaaS startup with 45 employees managing tenant workspaces, subscription billing, reporting, and support. "
            "Currently a single Django app and Notion trackers. Enterprise customers request SSO and audit logs. "
            "Budget: seed-stage lean ($3k/mo cloud cap). Scale: 300 business customers scaling to 2,000 this year. "
            "Priorities: multi-tenant isolation and fast onboarding."
        ),
        default_audience_mode="both",
    ),
}

COMPANY_PROFILES: dict[str, CompanyProfile] = {
    "apex_ecommerce": CompanyProfile(
        profile_id="apex_ecommerce",
        industry_id="ecommerce",
        display_name="Apex Retail & Warehouses",
        audience_mode="both",
        summary="Mid-size omnichannel retailer scaling multi-warehouse fulfillment.",
        reference_notes=[
            (
                "company_context.txt",
                "Apex operates 5 regional warehouses. Warehouse pick-pack scanners sync every 5 minutes via CSV today, "
                "causing overselling during flash sales.",
            )
        ],
    ),
    "carefirst_clinics": CompanyProfile(
        profile_id="carefirst_clinics",
        industry_id="healthcare",
        display_name="CareFirst Outpatient Network",
        audience_mode="both",
        summary="Regional clinic group modernizing intake, lab sync, and billing.",
        reference_notes=[
            (
                "clinic_ops.txt",
                "8 outpatient clinics rely on an on-prem EHR exported nightly; clinicians need real-time scheduling and consent logs.",
            )
        ],
    ),
    "paystream_fintech": CompanyProfile(
        profile_id="paystream_fintech",
        industry_id="banking_payments",
        display_name="PayStream Settlement Systems",
        audience_mode="software_architect",
        summary="B2B payment aggregator focused on ledger integrity and compliance.",
        reference_notes=[
            (
                "ledger_notes.txt",
                "Daily settlement closes at 18:00 IST. Current reconciliation uses manual CSV matching.",
            )
        ],
    ),
    "vidya_edtech": CompanyProfile(
        profile_id="vidya_edtech",
        industry_id="education",
        display_name="Vidya Hybrid Academy",
        audience_mode="business_owner",
        summary="Hybrid test-prep academy serving students across web and mobile.",
        reference_notes=[
            (
                "academy_notes.txt",
                "Sunday mock tests peak at 10,000 simultaneous students submitting MCQ assessments.",
            )
        ],
    ),
    "nova_saas": CompanyProfile(
        profile_id="nova_saas",
        industry_id="saas_startup",
        display_name="NovaFlow B2B SaaS",
        audience_mode="both",
        summary="Seed-stage SaaS moving upmarket into enterprise accounts.",
        reference_notes=[
            (
                "saas_architecture_notes.txt",
                "Current single PostgreSQL instance shares schemas across tenants; enterprise buyers ask for SSO and audit logs.",
            )
        ],
    ),
}


def list_industry_templates() -> list[IndustryTemplate]:
    """Return all configured industry templates."""
    return list(INDUSTRY_TEMPLATES.values())


def get_industry_template(industry_id: IndustryId) -> IndustryTemplate:
    """Return a configured industry template or raise KeyError."""
    if industry_id not in INDUSTRY_TEMPLATES:
        raise KeyError(f"Unknown industry template '{industry_id}'.")
    return INDUSTRY_TEMPLATES[industry_id]


def list_company_profiles(industry_id: IndustryId | None = None) -> list[CompanyProfile]:
    """Return seed company profiles, optionally filtered by industry."""
    profiles = list(COMPANY_PROFILES.values())
    if industry_id is not None:
        return [p for p in profiles if p.industry_id == industry_id]
    return profiles


def get_company_profile(profile_id: str) -> CompanyProfile:
    """Return a seed company profile or raise KeyError."""
    if profile_id not in COMPANY_PROFILES:
        raise KeyError(f"Unknown company profile '{profile_id}'.")
    return COMPANY_PROFILES[profile_id]
