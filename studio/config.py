"""Configuration and runtime settings for the Multi-Agent Content Studio."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DATA_DIR = BASE_DIR / "data"
PROFILES_DIR = DATA_DIR / "profiles"
RUNS_DIR = DATA_DIR / "runs"
METRICS_FILE = DATA_DIR / "metrics_history.json"
AUDIT_LOG_FILE = DATA_DIR / "audit_log.jsonl"
LOGS_DIR = BASE_DIR / "logs"
RUNS_LOG_FILE = LOGS_DIR / "runs.jsonl"

DEPRECATED_MODELS: frozenset[str] = frozenset(
    {
        "gemini-2.5-flash",
        "gemini-2.5-pro",
        "gemini-2.0-flash",
        "text-embedding-004",
        "imagen-3.0-generate-002",
        "imagen-4.0-generate-001",
    }
)

# Official Gemini Developer API paid-tier pricing per 1M tokens (USD)
# Reference: https://ai.google.dev/gemini-api/docs/pricing
DEFAULT_MODEL_PRICING_PER_1M_TOKENS: dict[str, dict[str, float]] = {
    "gemini-3.5-flash-lite": {"input": 0.30, "output": 2.50},
    "gemini-3.8-flash": {"input": 0.75, "output": 3.75},  # Intro pricing through Dec 31, 2026
    "gemini-4-hydrogen": {"input": 1.50, "output": 7.50},
    "gemini-embedding-001": {"input": 0.15, "output": 0.0},
    "mock": {"input": 0.0, "output": 0.0},
}

DEFAULT_MODEL_COSTS_PER_1M_TOKENS: dict[str, float] = {
    model: round((rates["input"] + rates["output"]) / 2.0, 4)
    for model, rates in DEFAULT_MODEL_PRICING_PER_1M_TOKENS.items()
}


def ensure_data_dirs() -> None:
    """Create persistent data and log directories if they do not exist."""
    for path in (DATA_DIR, PROFILES_DIR, RUNS_DIR, LOGS_DIR):
        path.mkdir(parents=True, exist_ok=True)


@dataclass
class StudioSettings:
    """Runtime settings for LLM, search, token caps, and loop guardrails."""

    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip())
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip())
    gemini_pro_model: str = field(default_factory=lambda: os.getenv("GEMINI_PRO_MODEL", "gemini-4-hydrogen").strip())
    reviewer_model: str = field(default_factory=lambda: os.getenv("REVIEWER_MODEL", "gemini-4-hydrogen").strip())
    gemini_embed_model: str = field(
        default_factory=lambda: os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001").strip()
    )
    gemini_image_model: str = field(
        default_factory=lambda: os.getenv("GEMINI_IMAGE_MODEL", "gemini-3.1-flash-image").strip()
    )
    llm_provider: str = field(default_factory=lambda: os.getenv("LLM_PROVIDER", "gemini").strip().lower())
    llm_timeout_seconds: float = field(default_factory=lambda: float(os.getenv("LLM_TIMEOUT_SECONDS", "90.0")))
    llm_max_retries: int = field(default_factory=lambda: int(os.getenv("LLM_MAX_RETRIES", "3")))
    llm_retry_base_delay: float = field(default_factory=lambda: float(os.getenv("LLM_RETRY_BASE_DELAY", "1.0")))
    call_pace_seconds: float = field(default_factory=lambda: float(os.getenv("CALL_PACE_SECONDS", "0.0")))
    max_output_tokens: int = field(default_factory=lambda: int(os.getenv("MAX_OUTPUT_TOKENS", "2048")))
    orchestrator_max_output_tokens: int = field(
        default_factory=lambda: int(os.getenv("ORCHESTRATOR_MAX_OUTPUT_TOKENS", "1024"))
    )
    business_arch_max_output_tokens: int = field(
        default_factory=lambda: int(os.getenv("BUSINESS_ARCH_MAX_OUTPUT_TOKENS", "1280"))
    )
    business_process_max_output_tokens: int = field(
        default_factory=lambda: int(os.getenv("BUSINESS_PROCESS_MAX_OUTPUT_TOKENS", "1024"))
    )
    software_arch_max_output_tokens: int = field(
        default_factory=lambda: int(os.getenv("SOFTWARE_ARCH_MAX_OUTPUT_TOKENS", "1400"))
    )
    data_arch_max_output_tokens: int = field(
        default_factory=lambda: int(os.getenv("DATA_ARCH_MAX_OUTPUT_TOKENS", "1280"))
    )
    cloud_infra_max_output_tokens: int = field(
        default_factory=lambda: int(os.getenv("CLOUD_INFRA_MAX_OUTPUT_TOKENS", "1024"))
    )
    security_arch_max_output_tokens: int = field(
        default_factory=lambda: int(os.getenv("SECURITY_ARCH_MAX_OUTPUT_TOKENS", "1280"))
    )
    arch_review_max_output_tokens: int = field(
        default_factory=lambda: int(os.getenv("ARCH_REVIEW_MAX_OUTPUT_TOKENS", "2048"))
    )
    layer_max_items: int = field(default_factory=lambda: int(os.getenv("LAYER_MAX_ITEMS", "8")))
    pipeline_mode: str = field(default_factory=lambda: os.getenv("PIPELINE_MODE", "full").strip().lower())
    max_processes: int = field(default_factory=lambda: int(os.getenv("MAX_PROCESSES", "5")))
    thinking_level: str = field(default_factory=lambda: os.getenv("THINKING_LEVEL", "LOW").strip().upper())
    tavily_api_key: str = field(default_factory=lambda: os.getenv("TAVILY_API_KEY", "").strip())
    max_revision_rounds: int = field(default_factory=lambda: int(os.getenv("MAX_REVISION_ROUNDS", "3")))
    max_review_rounds: int = field(default_factory=lambda: int(os.getenv("MAX_REVIEW_ROUNDS", "1")))
    max_reviewer_calls_per_run: int = field(
        default_factory=lambda: int(os.getenv("MAX_REVIEWER_CALLS_PER_RUN", "3"))
    )
    max_validation_rounds: int = field(default_factory=lambda: int(os.getenv("MAX_VALIDATION_ROUNDS", "2")))
    review_pass_threshold: int = field(default_factory=lambda: int(os.getenv("REVIEW_PASS_THRESHOLD", "8")))
    review_threshold: int = field(
        default_factory=lambda: int(os.getenv("REVIEW_THRESHOLD", os.getenv("REVIEW_PASS_THRESHOLD", "8")))
    )
    min_traceable_fact_ratio: float = field(default_factory=lambda: float(os.getenv("MIN_TRACEABLE_FACT_RATIO", "0.80")))
    min_requirement_coverage: float = field(default_factory=lambda: float(os.getenv("MIN_REQUIREMENT_COVERAGE", "1.0")))
    token_budget: int = field(default_factory=lambda: int(os.getenv("DEFAULT_TOKEN_BUDGET", "120000")))
    max_cost_usd: float = field(default_factory=lambda: float(os.getenv("MAX_COST_USD", "0.60")))
    model_costs_per_1m_tokens: dict[str, float] = field(
        default_factory=lambda: dict(DEFAULT_MODEL_COSTS_PER_1M_TOKENS)
    )
    model_pricing_per_1m_tokens: dict[str, dict[str, float]] = field(
        default_factory=lambda: {k: dict(v) for k, v in DEFAULT_MODEL_PRICING_PER_1M_TOKENS.items()}
    )
    default_cost_per_1m_tokens: float = 1.40
    demo_mode: bool = False
    enable_web_search: bool = True
    enable_image_generation: bool = False

    def __post_init__(self) -> None:
        for attr in ("gemini_model", "gemini_pro_model", "reviewer_model", "gemini_embed_model", "gemini_image_model"):
            val = getattr(self, attr, "")
            if val in DEPRECATED_MODELS:
                logger.warning(
                    "Configured %s='%s' is deprecated (see https://ai.google.dev/gemini-api/docs/deprecations).",
                    attr,
                    val,
                )

    def use_demo_mode(self) -> bool:
        """Return True when explicitly enabled, mock provider selected, or no Gemini API key is configured."""
        if self.demo_mode or self.llm_provider == "mock":
            return True
        if self.llm_provider == "gemini":
            return not bool(self.gemini_api_key)
        return False

    def estimate_cost_usd(
        self,
        model_name: str,
        tokens: int,
        *,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
    ) -> float:
        """Estimate USD cost using input/output token rates when available, else blended rate."""
        if input_tokens is not None and output_tokens is not None and model_name in self.model_pricing_per_1m_tokens:
            rates = self.model_pricing_per_1m_tokens[model_name]
            cost = (max(0, input_tokens) / 1_000_000) * rates["input"] + (
                max(0, output_tokens) / 1_000_000
            ) * rates["output"]
            return round(cost, 6)
        rate = self.model_costs_per_1m_tokens.get(model_name, self.default_cost_per_1m_tokens)
        return round((max(0, tokens) / 1_000_000) * rate, 6)
