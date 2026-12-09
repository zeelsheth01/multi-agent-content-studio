"""Deterministic brief completeness checker (plain code, never delegated to the LLM)."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

REQUIRED_CHECKLIST_ITEMS: tuple[tuple[str, str], ...] = (
    ("industry", "What industry or domain does the company operate in?"),
    ("company_size", "Roughly how many employees, teams, or locations does the company have?"),
    ("departments_or_operations", "Which main departments or core business operations need to be covered?"),
    ("existing_systems", "What key existing software, spreadsheets, or legacy systems are already in use (or is this greenfield)?"),
    ("compliance_or_regulatory", "Are there specific compliance, privacy, or regulatory requirements (e.g., PCI, HIPAA, GDPR, SOC 2, or none)?"),
    ("budget_or_constraints", "What budget tier, timeline, or operational constraints apply?"),
    ("scale_and_growth", "What current volume/scale and 12-24 month growth expectations should the architecture support?"),
    ("priorities", "What are the top 1-2 business or technical priorities to solve first?"),
)

_CHECKLIST_PATTERNS: dict[str, re.Pattern[str]] = {
    "industry": re.compile(
        r"\b(?:e-?commerce|retail|healthcare|clinic|hospital|medical|bank(?:ing)?|fintech|payment|edtech|education|academy|school|saas|logistics|manufacturing|insurance|hospitality|marketplace|apparel)\b",
        re.IGNORECASE,
    ),
    "company_size": re.compile(
        r"(?:\b\d+\s*(?:employees?|staff|people|engineers?|clinics?|stores?|warehouses?|locations?|branches?|seats?)\b|\b(?:solo|startup|seed-?stage|smb|mid-?size|enterprise)\b)",
        re.IGNORECASE,
    ),
    "departments_or_operations": re.compile(
        r"\b(?:departments?|operations?|workflows?|inventory|warehouse|fulfillment|delivery|billing|claims|scheduling|onboarding|ledger|settlement|fraud|payroll|hr|finance|sales|support|admissions|assessments|lms)\b",
        re.IGNORECASE,
    ),
    "existing_systems": re.compile(
        r"(?:\b(?:existing|current(?:ly)?|legacy|on-?prem|using|built on|running)\b.{0,45}\b(?:erp|crm|ehr|moodle|django|java|postgres(?:ql)?|mysql|sheets?|excel|spreadsheets?|notion|csv|monolith|sap|salesforce|none|greenfield|manual)\b|\b(?:greenfield|no existing systems)\b)",
        re.IGNORECASE,
    ),
    "compliance_or_regulatory": re.compile(
        r"\b(?:compliance|regulatory|regulation|payment-?card|pci(?:-?dss)?|hipaa|gdpr|soc\s*2|iso\s*27001|dpdp|rbi|kyc|aml|phi|privacy|no compliance|sso|audit\s+logs?)\b",
        re.IGNORECASE,
    ),
    "budget_or_constraints": re.compile(
        r"\b(?:budget|cost|cap|constrained|lean|low|medium|moderate|high|timeline|months?|weeks?|\$\s*\d|₹\s*\d|inr|usd)\b",
        re.IGNORECASE,
    ),
    "scale_and_growth": re.compile(
        r"(?:\b\d[\d,]*\+?\s*(?:daily|monthly|annual(?:ly)?|concurrent|users?|customers?|orders?|transactions?|visits?|requests?|req/s|rps)\b|\b(?:growth|growing|scaling|scale|2x|3x|5x|10x|peak)\b)",
        re.IGNORECASE,
    ),
    "priorities": re.compile(
        r"\b(?:priorit(?:y|ies)|top goal|focus(?:ed)? on|must avoid|main pain|goal is|bottleneck|zero overselling|reliability|latency|isolation|auditability)\b",
        re.IGNORECASE,
    ),
}


class BriefCompletenessReport(BaseModel):
    """Deterministic completeness assessment of an architecture company brief."""

    present_items: list[str] = Field(default_factory=list)
    missing_items: list[str] = Field(default_factory=list)
    evidence_by_item: dict[str, str] = Field(default_factory=dict)
    is_complete: bool = False


def assess_brief_completeness(
    brief: str,
    extracted_evidence: dict[str, str] | None = None,
) -> BriefCompletenessReport:
    """Deterministically evaluate the 8-item brief checklist without trusting LLM completeness flags.

    An item counts as present when plain-code pattern matching finds concrete evidence in `brief`.
    If `extracted_evidence` supplies a short quote/span for an item, that span is only accepted
    when its key tokens actually appear inside `brief` (preventing hallucinated completeness).
    """
    text = (brief or "").strip()
    brief_lower = text.lower()
    extracted = extracted_evidence or {}

    present: list[str] = []
    missing: list[str] = []
    evidence: dict[str, str] = {}

    for key, _question in REQUIRED_CHECKLIST_ITEMS:
        pattern = _CHECKLIST_PATTERNS[key]
        match = pattern.search(text)
        if match:
            present.append(key)
            evidence[key] = match.group(0).strip()
            continue

        # Secondary check: only credit LLM-extracted evidence if grounded in actual brief tokens
        candidate = str(extracted.get(key, "") or "").strip()
        if candidate and candidate.lower() not in {"unknown", "missing", "none", "n/a", "unspecified"}:
            cand_tokens = [tok for tok in re.findall(r"[a-z0-9]+", candidate.lower()) if len(tok) >= 3]
            if cand_tokens and any(tok in brief_lower for tok in cand_tokens) and pattern.search(candidate):
                present.append(key)
                evidence[key] = candidate[:120]
                continue

        missing.append(key)

    return BriefCompletenessReport(
        present_items=present,
        missing_items=missing,
        evidence_by_item=evidence,
        is_complete=len(missing) == 0,
    )


def default_question_for_item(checklist_item: str) -> str:
    """Return the fallback clarifying question text for a missing checklist key."""
    for key, question in REQUIRED_CHECKLIST_ITEMS:
        if key == checklist_item:
            return question
    return f"Please clarify details regarding: {checklist_item}"
