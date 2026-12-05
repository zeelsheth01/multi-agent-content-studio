"""Web search (Tavily / DuckDuckGo) and clean web page reader tools for the Researcher agent."""

from __future__ import annotations

import httpx
from bs4 import BeautifulSoup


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
    except Exception:
        return []


def read_webpage(url: str, max_chars: int = 3500) -> str:
    """Fetch a web page and extract clean readable text."""
    try:
        resp = httpx.get(
            url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; MultiAgentContentStudio/1.0)"},
            follow_redirects=True,
            timeout=10.0,
        )
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        for tag in soup(["script", "style", "noscript", "header", "footer", "nav"]):
            tag.decompose()
        text = "\n".join(line.strip() for line in soup.get_text("\n").splitlines() if line.strip())
        return text[:max_chars]
    except Exception:
        return ""
