"""Web search (Tavily), webpage reader, claim extraction, and deterministic citation verification."""

from __future__ import annotations

import logging
import re
from difflib import SequenceMatcher
from typing import Any, Callable

import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

# Support ASCII, Devanagari (Hindi), and Gujarati tokens
_TOKEN_RE = re.compile(r"[a-z0-9\u0900-\u097f\u0a80-\u0aff]+")
_NUMBER_RE = re.compile(r"\b\d+(?:,\d+)*(?:\.\d+)?%?\b")
_SENTENCE_SPLIT_RE = re.compile(r"(?:[\n\u0964]+|(?<!\d)[.!?]+(?=\s|$))")
_TIMESTAMP_PREFIX_RE = re.compile(r"\[\d{1,2}:\d{2}(?:\s*-\s*\d{1,2}:\d{2})?\]")
_CITATION_TAG_RE = re.compile(r"\[(F\d+)\]")

_PERCENT_RE = re.compile(r"\b\d+(?:\.\d+)?%")
_PRICE_RE = re.compile(
    r"(?:₹|rs\.?|inr|\$|usd|eur)\s*[\d,]+(?:\.\d+)?|\b[\d,]+(?:\.\d+)?\s*(?:rs|inr|lakh|lakhs|crore|crores|rupees)\b",
    re.IGNORECASE,
)
_SPEC_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:mah|wh|w|gb|tb|mb|mp|hz|ghz|mhz|fps|sq\.?\s*ft|km|hrs?|hours?|mins?|minutes?|days?|nm)\b",
    re.IGNORECASE,
)
_DATE_RE = re.compile(
    r"\b(?:19|20)\d{2}\b|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2}\b|\b\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b",
    re.IGNORECASE,
)
_MULTIPLIER_RE = re.compile(r"\b\d+(?:\.\d+)?x\b", re.IGNORECASE)

_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "have", "has", "into", "over", "more", "than", "when", "most", "now", "per",
}


def search_tavily(query: str, api_key: str, max_results: int = 5) -> list[dict[str, str]]:
    """Query Tavily Search API when a key is provided."""
    if not api_key:
        return []
    try:
        resp = httpx.post(
            "https://api.tavily.com/search",
            json={"api_key": api_key, "query": query, "max_results": max_results},
            timeout=12.0,
        )
        resp.raise_for_status()
        data = resp.json()
        return [
            {
                "title": item.get("title", ""),
                "url": item.get("url", ""),
                "snippet": item.get("content", "")[:500],
            }
            for item in data.get("results", [])
        ]
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Tavily search failed for query '%s': %s", query, exc)
        return []


def _extract_visible_text(html_body: str, max_chars: int = 8000) -> str:
    soup = BeautifulSoup(html_body, "html.parser")
    for tag in soup(["script", "style", "noscript", "header", "footer", "nav"]):
        tag.decompose()
    text = "\n".join(line.strip() for line in soup.get_text("\n").splitlines() if line.strip())
    return text[:max_chars]


def fetch_webpage_with_status(url: str, max_chars: int = 8000) -> tuple[int | None, str, str]:
    """Fetch a URL and return `(http_status, extracted_text, error_message)`."""
    try:
        resp = httpx.get(
            url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; MultiAgentContentStudio/1.0)"},
            follow_redirects=True,
            timeout=10.0,
        )
        text = _extract_visible_text(resp.text, max_chars=max_chars) if resp.status_code < 400 else ""
        return resp.status_code, text, ""
    except (httpx.HTTPError, ValueError) as exc:
        return None, "", str(exc)


def read_webpage(url: str, max_chars: int = 3500) -> str:
    """Fetch a web page and extract clean readable text."""
    status, text, _err = fetch_webpage_with_status(url, max_chars=max_chars)
    if status is None or status >= 400:
        return ""
    return text


def fuzzy_claim_match(claim: str, page_text: str) -> float:
    """Return a [0.0, 1.0] similarity score supporting ASCII, Devanagari, and Gujarati tokens."""
    if not claim.strip() or not page_text.strip():
        return 0.0

    norm_claim_src = re.sub(r"(?<=\d),(?=\d)", "", claim.lower())
    norm_page_src = re.sub(r"(?<=\d),(?=\d)", "", page_text.lower())
    norm_claim = " ".join(_TOKEN_RE.findall(norm_claim_src))
    norm_page = " ".join(_TOKEN_RE.findall(norm_page_src))
    if not norm_claim or not norm_page:
        return 0.0
    if norm_claim in norm_page:
        return 1.0

    claim_tokens = [t for t in norm_claim.split() if len(t) >= 2 and t not in _STOPWORDS]
    page_token_set = set(norm_page.split())
    token_recall = (
        sum(1 for t in claim_tokens if t in page_token_set) / len(claim_tokens)
        if claim_tokens
        else 0.0
    )

    claim_numbers = _NUMBER_RE.findall(norm_claim_src)
    number_recall = (
        sum(1 for num in claim_numbers if num.rstrip("%") in norm_page) / len(claim_numbers)
        if claim_numbers
        else 1.0
    )

    segments = [seg.strip() for seg in _SENTENCE_SPLIT_RE.split(page_text) if len(seg.strip()) >= 8]
    best_seq = 0.0
    for seg in segments[:250]:
        seg_norm = " ".join(_TOKEN_RE.findall(seg.lower()))
        if not seg_norm:
            continue
        ratio = SequenceMatcher(None, norm_claim, seg_norm).ratio()
        if ratio > best_seq:
            best_seq = ratio

    blended = (0.55 * token_recall + 0.45 * best_seq) * (0.4 + 0.6 * number_recall)
    return round(min(1.0, max(0.0, blended)), 4)


def extract_draft_claims(
    edited_body: str,
    facts: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Extract numeric/factual sentences (prices, %, specs, dates, [Fx] tags) from a draft body."""
    if not edited_body.strip():
        return []

    fact_map = {str(f.get("fact_id", "")): f for f in (facts or []) if f.get("fact_id")}
    claims: list[dict[str, Any]] = []

    for raw_line in edited_body.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        # Strip video timestamps like [00:25 - 02:30] before splitting/scanning
        cleaned_line = _TIMESTAMP_PREFIX_RE.sub("", stripped).strip()
        if not cleaned_line:
            continue

        for segment in _SENTENCE_SPLIT_RE.split(cleaned_line):
            sent = segment.strip(" -*\t")
            if len(sent) < 8:
                continue
            cited_ids = _CITATION_TAG_RE.findall(sent)
            categories: list[str] = []
            if cited_ids:
                categories.append("citation")
            if _PERCENT_RE.search(sent):
                categories.append("percentage")
            if _PRICE_RE.search(sent):
                categories.append("price")
            if _SPEC_RE.search(sent):
                categories.append("spec")
            if _DATE_RE.search(sent):
                categories.append("date")
            if _MULTIPLIER_RE.search(sent):
                categories.append("metric")

            if not categories:
                continue

            clean_sentence = _CITATION_TAG_RE.sub("", sent).strip()
            matched_facts = [fact_map[fid] for fid in cited_ids if fid in fact_map]
            claims.append(
                {
                    "sentence": sent,
                    "clean_sentence": clean_sentence,
                    "cited_fact_ids": cited_ids,
                    "matched_facts": matched_facts,
                    "is_uncited_factual": len(cited_ids) == 0,
                    "categories": categories,
                }
            )
    return claims


def _verify_fact_source(
    *,
    fid: str,
    fact_claim: str,
    url: str,
    internal_corpus: str,
    fetch_fn: Callable[[str], tuple[int | None, str, str]],
    url_cache: dict[str, tuple[int | None, str, str]],
    match_threshold: float,
) -> tuple[bool, int | None, float, str]:
    """Verify `fact_claim` against its `url` (or `internal_corpus`)."""
    if url.startswith(("http://", "https://")):
        if url not in url_cache:
            url_cache[url] = fetch_fn(url)
        status_code, page_text, err = url_cache[url]
        if status_code is None or status_code >= 400:
            reason = err or f"HTTP {status_code}"
            return False, status_code, 0.0, f"[{fid}] Source URL unreachable ({reason}): {url}"
        score = fuzzy_claim_match(fact_claim, page_text)
        if score >= match_threshold:
            return True, status_code, score, f"Verified via HTTP {status_code} (fuzzy={score:.2f})."
        return (
            False,
            status_code,
            score,
            f"[{fid}] Claim not found in fetched page (HTTP {status_code}, fuzzy={score:.2f}): {url}",
        )

    score = fuzzy_claim_match(fact_claim, internal_corpus)
    if score >= 0.35:
        return True, None, score, f"Matched internal brand/RAG corpus (fuzzy={score:.2f})."
    return False, None, score, f"[{fid}] Internal source claim not matched in brand/RAG corpus."


def verify_citations(
    facts: list[dict[str, Any]],
    *,
    cited_fact_ids: list[str] | None = None,
    edited_body: str = "",
    internal_corpus: str = "",
    allow_network: bool = True,
    fetcher: Callable[[str], tuple[int | None, str, str]] | None = None,
    match_threshold: float = 0.45,
) -> tuple[list[dict[str, Any]], float, list[str], str]:
    """Verify draft claims and cited source URLs/corpus deterministically.

    In offline demo mode (`allow_network=False`), returns `mock_skipped` records with
    `traceable_fact_ratio = 0.0` so mock facts never count as verified.
    """
    fact_map = {str(f.get("fact_id", "")): f for f in (facts or []) if f.get("fact_id")}
    draft_claims = extract_draft_claims(edited_body, facts) if edited_body.strip() else []

    if not allow_network:
        mock_items: list[dict[str, Any]] = []
        if draft_claims:
            for item in draft_claims:
                fid = item["cited_fact_ids"][0] if item["cited_fact_ids"] else "UNCITED"
                src_url = (
                    str(fact_map[fid].get("source_url", ""))
                    if fid in fact_map
                    else ""
                )
                mock_items.append(
                    {
                        "claim": item["sentence"],
                        "status": "mock_skipped",
                        "matched_fact_id": fid,
                        "source_url": src_url,
                        "http_status": None,
                        "fuzzy_score": 0.0,
                        "note": "MOCK offline mode: external verification skipped (not counted as verified).",
                    }
                )
        else:
            for fact in facts or []:
                mock_items.append(
                    {
                        "claim": str(fact.get("claim", "")),
                        "status": "mock_skipped",
                        "matched_fact_id": str(fact.get("fact_id", "")),
                        "source_url": str(fact.get("source_url", "")),
                        "http_status": None,
                        "fuzzy_score": 0.0,
                        "note": "MOCK offline mode: external verification skipped (not counted as verified).",
                    }
                )
        # Mock facts must never count as verified
        return mock_items, 0.0, [], "mock_skipped"

    fetch_fn = fetcher or (lambda u: fetch_webpage_with_status(u))
    url_cache: dict[str, tuple[int | None, str, str]] = {}
    verifications: list[dict[str, Any]] = []
    flagged_issues: list[str] = []
    verified_count = 0

    if draft_claims:
        for dc in draft_claims:
            if dc["is_uncited_factual"]:
                msg = f"Uncited factual claim in draft ({', '.join(dc['categories'])}): \"{dc['sentence']}\""
                flagged_issues.append(msg)
                verifications.append(
                    {
                        "claim": dc["sentence"],
                        "status": "unverified",
                        "matched_fact_id": "UNCITED",
                        "source_url": "",
                        "http_status": None,
                        "fuzzy_score": 0.0,
                        "note": "Uncited numeric/factual sentence in draft.",
                    }
                )
                continue

            # Check every [Fx] citation attached to this draft sentence
            for fid in dc["cited_fact_ids"]:
                fact = fact_map.get(fid)
                if fact is None:
                    msg = f"[{fid}] Unknown citation in draft: \"{dc['sentence']}\""
                    flagged_issues.append(msg)
                    verifications.append(
                        {
                            "claim": dc["sentence"],
                            "status": "unverified",
                            "matched_fact_id": fid,
                            "source_url": "",
                            "http_status": None,
                            "fuzzy_score": 0.0,
                            "note": msg,
                        }
                    )
                    continue

                fact_claim = str(fact.get("claim", ""))
                url = str(fact.get("source_url", "")).strip()
                draft_fidelity = fuzzy_claim_match(dc["clean_sentence"], fact_claim)
                if draft_fidelity < 0.40:
                    msg = (
                        f"Distorted citation [{fid}]: draft claim \"{dc['clean_sentence']}\" "
                        f"does not match source fact \"{fact_claim}\" (fidelity={draft_fidelity:.2f})."
                    )
                    flagged_issues.append(msg)
                    verifications.append(
                        {
                            "claim": dc["sentence"],
                            "status": "unverified",
                            "matched_fact_id": fid,
                            "source_url": url,
                            "http_status": None,
                            "fuzzy_score": draft_fidelity,
                            "note": msg,
                        }
                    )
                    continue

                ok, status_code, src_score, src_note = _verify_fact_source(
                    fid=fid,
                    fact_claim=fact_claim,
                    url=url,
                    internal_corpus=internal_corpus,
                    fetch_fn=fetch_fn,
                    url_cache=url_cache,
                    match_threshold=match_threshold,
                )
                if ok:
                    verified_count += 1
                    verifications.append(
                        {
                            "claim": dc["sentence"],
                            "status": "verified",
                            "matched_fact_id": fid,
                            "source_url": url,
                            "http_status": status_code,
                            "fuzzy_score": min(draft_fidelity, src_score),
                            "note": src_note,
                        }
                    )
                else:
                    flagged_issues.append(src_note)
                    verifications.append(
                        {
                            "claim": dc["sentence"],
                            "status": "unverified",
                            "matched_fact_id": fid,
                            "source_url": url,
                            "http_status": status_code,
                            "fuzzy_score": src_score,
                            "note": src_note,
                        }
                    )

        total_checks = len(verifications)
        ratio = round(verified_count / total_checks, 4) if total_checks else 1.0
        return verifications, ratio, flagged_issues, "deterministic_url_check"

    # Fallback when no edited_body / draft claims are present: verify cited research facts directly
    if not facts:
        return [], 1.0 if not cited_fact_ids else 0.0, [], "no_facts"

    cited_set = set(cited_fact_ids or [])
    target_facts = [f for f in facts if not cited_set or f.get("fact_id") in cited_set] or facts
    for fact in target_facts:
        fid = str(fact.get("fact_id", ""))
        claim = str(fact.get("claim", ""))
        url = str(fact.get("source_url", "")).strip()
        ok, status_code, score, note = _verify_fact_source(
            fid=fid,
            fact_claim=claim,
            url=url,
            internal_corpus=internal_corpus,
            fetch_fn=fetch_fn,
            url_cache=url_cache,
            match_threshold=match_threshold,
        )
        if ok:
            verified_count += 1
        else:
            flagged_issues.append(note)
        verifications.append(
            {
                "claim": claim,
                "status": "verified" if ok else "unverified",
                "matched_fact_id": fid,
                "source_url": url,
                "http_status": status_code,
                "fuzzy_score": score,
                "note": note,
            }
        )

    ratio = round(verified_count / len(target_facts), 4) if target_facts else 0.0
    return verifications, ratio, flagged_issues, "deterministic_url_check"
