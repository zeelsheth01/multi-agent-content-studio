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
LOGS_DIR = BASE_DIR / "logs"
RUNS_LOG_FILE = LOGS_DIR / "runs.jsonl"

DEFAULT_MODEL_COSTS_PER_1M_TOKENS: dict[str, float] = {
    "gemini-2.5-flash": 0.35,
    "gemini-2.5-pro": 2.50,
    "gemini-2.0-flash": 0.25,
    "mock": 0.0,
}


def ensure_data_dirs() -> None:
    """Create persistent data and log directories if they do not exist."""
    for path in (DATA_DIR, PROFILES_DIR, RUNS_DIR, LOGS_DIR):
        path.mkdir(parents=True, exist_ok=True)


@dataclass
class StudioSettings:
    """Runtime settings for LLM, search, and loop guardrails."""

    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip())
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-2.5-flash"))
    gemini_pro_model: str = field(default_factory=lambda: os.getenv("GEMINI_PRO_MODEL", "gemini-2.5-pro"))
    reviewer_model: str = field(default_factory=lambda: os.getenv("REVIEWER_MODEL", "gemini-2.5-pro").strip())
    gemini_embed_model: str = field(default_factory=lambda: os.getenv("GEMINI_EMBED_MODEL", "text-embedding-004"))
    llm_provider: str = field(default_factory=lambda: os.getenv("LLM_PROVIDER", "gemini").strip().lower())
    llm_timeout_seconds: float = field(default_factory=lambda: float(os.getenv("LLM_TIMEOUT_SECONDS", "30.0")))
    llm_max_retries: int = field(default_factory=lambda: int(os.getenv("LLM_MAX_RETRIES", "3")))
    llm_retry_base_delay: float = field(default_factory=lambda: float(os.getenv("LLM_RETRY_BASE_DELAY", "1.0")))
    tavily_api_key: str = field(default_factory=lambda: os.getenv("TAVILY_API_KEY", "").strip())
    max_revision_rounds: int = field(default_factory=lambda: int(os.getenv("MAX_REVISION_ROUNDS", "3")))
    review_pass_threshold: int = field(default_factory=lambda: int(os.getenv("REVIEW_PASS_THRESHOLD", "8")))
    min_traceable_fact_ratio: float = field(default_factory=lambda: float(os.getenv("MIN_TRACEABLE_FACT_RATIO", "0.80")))
    token_budget: int = field(default_factory=lambda: int(os.getenv("DEFAULT_TOKEN_BUDGET", "120000")))
    model_costs_per_1m_tokens: dict[str, float] = field(
        default_factory=lambda: dict(DEFAULT_MODEL_COSTS_PER_1M_TOKENS)
    )
    default_cost_per_1m_tokens: float = 0.50
    demo_mode: bool = False
    enable_web_search: bool = True
    enable_image_generation: bool = False

    def estimate_cost_usd(self, model_name: str, tokens: int) -> float:
        """Estimate USD cost for `tokens` using configurable per-model rates."""
        rate = self.model_costs_per_1m_tokens.get(model_name, self.default_cost_per_1m_tokens)
        return round((max(0, tokens) / 1_000_000) * rate, 6)

    def use_demo_mode(self) -> bool:
        """Return True when explicitly enabled, mock provider selected, or no Gemini API key is configured."""
        if self.demo_mode or self.llm_provider == "mock":
            return True
        if self.llm_provider == "gemini":
            return not bool(self.gemini_api_key)
        return False
