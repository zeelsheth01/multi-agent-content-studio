"""Configuration and runtime settings for the Multi-Agent Content Studio."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DATA_DIR = BASE_DIR / "data"
PROFILES_DIR = DATA_DIR / "profiles"
RUNS_DIR = DATA_DIR / "runs"
METRICS_FILE = DATA_DIR / "metrics_history.json"
AUDIT_LOG_FILE = DATA_DIR / "audit_log.jsonl"


def ensure_data_dirs() -> None:
    """Create persistent data directories if they do not exist."""
    for path in (DATA_DIR, PROFILES_DIR, RUNS_DIR):
        path.mkdir(parents=True, exist_ok=True)


@dataclass
class StudioSettings:
    """Runtime settings for LLM, search, and loop guardrails."""

    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip())
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-2.5-flash"))
    gemini_pro_model: str = field(default_factory=lambda: os.getenv("GEMINI_PRO_MODEL", "gemini-2.5-pro"))
    gemini_embed_model: str = field(default_factory=lambda: os.getenv("GEMINI_EMBED_MODEL", "text-embedding-004"))
    tavily_api_key: str = field(default_factory=lambda: os.getenv("TAVILY_API_KEY", "").strip())
    max_revision_rounds: int = field(default_factory=lambda: int(os.getenv("MAX_REVISION_ROUNDS", "3")))
    review_pass_threshold: int = field(default_factory=lambda: int(os.getenv("REVIEW_PASS_THRESHOLD", "8")))
    token_budget: int = field(default_factory=lambda: int(os.getenv("DEFAULT_TOKEN_BUDGET", "120000")))
    demo_mode: bool = False
    enable_web_search: bool = True
    enable_image_generation: bool = False

    def use_demo_mode(self) -> bool:
        """Return True when explicitly enabled or when no Gemini API key is configured."""
        return self.demo_mode or not bool(self.gemini_api_key)
