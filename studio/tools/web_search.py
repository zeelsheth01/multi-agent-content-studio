"""Web search (Tavily), webpage reader, and deterministic URL/claim verification tools."""

from __future__ import annotations

import logging
import re
from difflib import SequenceMatcher
from typing import Any, Callable

import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_NUMBER_RE = re.compile(r"\b\d+(?:\.\d+)?%?\b")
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
    """Return a [0.0, 1.0] similarity score measuring whether `claim` appears in `page_text`."""
    if not claim.strip() or not page_text.strip():
        return 0.0

    norm_claim = " ".join(_TOKEN_RE.findall(claim.lower()))
    norm_page = " ".join(_TOKEN_RE.findall(page_text.lower()))
    if not norm_claim or not norm_page:
        return 0.0
    if norm_claim in norm_page:
        return 1.0

    # Key-token & numeric-token recall
    claim_tokens = [t for t in norm_claim.split() if len(t) > 2 and t not in _STOPWORDS]
    page_token_set = set(norm_page.split())
    token_recall = (
        sum(1 for t in claim_tokens if t in page_token_set) / len(claim_tokens)
        if claim_tokens
        else 0.0
    )

    claim_numbers = _NUMBER_RE.findall(claim.lower())
    number_recall = (
        sum(1 for num in claim_numbers if num.rstrip("%") in norm_page) / len(claim_numbers)
        if claim_numbers
        else 1.0
    )

    # Best SequenceMatcher ratio across sentence/line windows of the fetched page
    segments = [seg.strip() for seg in re.split(r"[\n.!?]+", page_text) if len(seg.strip()) >= 12]
    best_seq = 0.0
    for seg in segments[:250]:
        seg_norm = " ".join(_TOKEN_RE.findall(seg.lower()))
        if not seg_norm:
            continue
        ratio = SequenceMatcher(None, norm_claim, seg_norm).ratio()
        if ratio > best_seq:
            best_seq = ratio

    blended = (0.50 * token_recall + 0.50 * best_seq) * (0.5 + 0.5 * number_recall)
    return round(min(1.0, max(0.0, blended)), 4)


def verify_citations(
    facts: list[dict[str, Any]],
    *,
    cited_fact_ids: list[str] | None = None,
    internal_corpus: str = "",
    allow_network: bool = True,
    fetcher: Callable[[str], tuple[int | None, str, str]] | None = None,
    match_threshold: float = 0.45,
) -> tuple[list[dict[str, Any]], float, list[str], str]:
    """Verify cited facts against their source URLs or internal corpus.

    Returns `(verifications, traceable_fact_ratio, flagged_issues, verification_mode)`.
    """
    if not facts:
        return [], 1.0 if not cited_fact_ids else 0.0, [], "no_facts"

    cited_set = set(cited_fact_ids or [])
    target_facts = [f for f in facts if not cited_set or f.get("fact_id") in cited_set]
    if not target_facts:
        target_facts = facts

    fetch_fn = fetcher or (lambda u: fetch_webpage_with_status(u))
    url_cache: dict[str, tuple[int | None, str, str]] = {}
    verifications: list[dict[str, Any]] = []
    flagged_issues: list[str] = []
    verified_count = 0

    for fact in target_facts:
        fid = str(fact.get("fact_id", ""))
        claim = str(fact.get("claim", ""))
        url = str(fact.get("source_url", "")).strip()

        if url.startswith(("http://", "https://")):
            if not allow_network:
                verifications.append(
                    {
                        "claim": claim,
                        "status": "mock_skipped",
                        "matched_fact_id": fid,
                        "source_url": url,
                        "http_status": None,
                        "fuzzy_score": 0.0,
                        "note": "Offline mock mode: external HTTP verification skipped.",
                    }
                )
                verified_count += 1
                continue

            if url not in url_cache:
                url_cache[url] = fetch_fn(url)
            status_code, page_text, err = url_cache[url]
            if status_code is None or status_code >= 400:
                reason = err or f"HTTP {status_code}"
                flagged_issues.append(f"[{fid}] Source URL unreachable ({reason}): {url}")
                verifications.append(
                    {
                        "claim": claim,
                        "status": "unverified",
                        "matched_fact_id": fid,
                        "source_url": url,
                        "http_status": status_code,
                        "fuzzy_score": 0.0,
                        "note": f"URL fetch failed: {reason}",
                    }
                )
                continue

            score = fuzzy_claim_match(claim, page_text)
            if score >= match_threshold:
                verified_count += 1
                verifications.append(
                    {
                        "claim": claim,
                        "status": "verified",
                        "matched_fact_id": fid,
                        "source_url": url,
                        "http_status": status_code,
                        "fuzzy_score": score,
                        "note": f"Verified via HTTP {status_code} (fuzzy={score:.2f}).",
                    }
                )
            else:
                flagged_issues.append(
                    f"[{fid}] Claim not found in fetched page (HTTP {status_code}, fuzzy={score:.2f}): {url}"
                )
                verifications.append(
                    {
                        "claim": claim,
                        "status": "unverified",
                        "matched_fact_id": fid,
                        "source_url": url,
                        "http_status": status_code,
                        "fuzzy_score": score,
                        "note": f"HTTP {status_code} returned, but claim text did not match page (fuzzy={score:.2f}).",
                    }
                )
        else:
            # Internal / RAG / onboarding source
            score = fuzzy_claim_match(claim, internal_corpus)
            if score >= 0.35 or not allow_network:
                verified_count += 1
                verifications.append(
                    {
                        "claim": claim,
                        "status": "verified" if allow_network else "mock_skipped",
                        "matched_fact_id": fid,
                        "source_url": url,
                        "http_status": None,
                        "fuzzy_score": score,
                        "note": "Matched internal brand/RAG corpus." if allow_network else "Offline mock internal check.",
                    }
                )
            else:
                flagged_issues.append(f"[{fid}] Internal source claim not matched in brand/RAG corpus.")
                verifications.append(
                    {
                        "claim": claim,
                        "status": "unverified",
                        "matched_fact_id": fid,
                        "source_url": url,
                        "http_status": None,
                        "fuzzy_score": score,
                        "note": "Internal claim did not match onboarding/RAG corpus.",
                    }
                )

    ratio = round(verified_count / len(target_facts), 4) if target_facts else 0.0
    mode = "deterministic_url_check" if allow_network else "mock_skipped"
    return verifications, ratio, flagged_issues, mode
