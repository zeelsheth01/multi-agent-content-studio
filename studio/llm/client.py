"""Pluggable LLMProvider interface, Google Gemini implementation, and Offline Mock provider."""

from __future__ import annotations

import json
import logging
import random
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Callable, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from studio.config import StudioSettings
from studio.llm.demo_responses import build_demo_response

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

TRANSIENT_HTTP_CODES = {429, 500, 502, 503, 504}


class LLMResponseFormatError(ValueError):
    """Raised when an LLM fails structured JSON / schema validation even after retry."""


class LLMProvider(ABC):
    """Abstract provider interface so Gemini or alternative LLM backends can be swapped by config."""

    is_demo: bool = False
    last_grounding_dropped: bool = False
    last_retries: int = 0
    last_model_used: str = ""
    last_input_tokens: int | None = None
    last_output_tokens: int | None = None

    @abstractmethod
    def generate_structured(
        self,
        *,
        role: str,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        use_search: bool = False,
        use_pro: bool = False,
        model_override: str | None = None,
        max_output_tokens_override: int | None = None,
    ) -> tuple[T, int]:
        """Generate a validated Pydantic model and return `(result, tokens_used)`."""

    @abstractmethod
    def embed_texts(self, texts: list[str]) -> list[list[float]] | None:
        """Return dense embeddings for texts, or None if embeddings are unavailable."""

    @abstractmethod
    def generate_image(self, prompt: str, output_path: Path) -> str:
        """Generate an image to `output_path` and return saved path or ''."""


class MockDemoProvider(LLMProvider):
    """Deterministic offline mock provider (never calls external APIs)."""

    def __init__(self, settings: StudioSettings) -> None:
        self.settings = settings
        self.is_demo = True
        self.last_grounding_dropped = False
        self.last_retries = 0
        self.last_model_used = "mock"
        self.last_input_tokens = 0
        self.last_output_tokens = 0

    def generate_structured(
        self,
        *,
        role: str,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        use_search: bool = False,
        use_pro: bool = False,
        model_override: str | None = None,
        max_output_tokens_override: int | None = None,
    ) -> tuple[T, int]:
        self.last_grounding_dropped = False
        self.last_retries = 0
        self.last_model_used = "mock"
        raw_dict = build_demo_response(role, user_prompt)
        return response_model.model_validate(raw_dict), 850

    def embed_texts(self, texts: list[str]) -> list[list[float]] | None:
        return None

    def generate_image(self, prompt: str, output_path: Path) -> str:
        return ""


def _get_api_error_cls() -> type[Exception]:
    """Return google.genai.errors.APIError when installed, else a dummy never-matched subclass."""
    try:
        from google.genai import errors as genai_errors  # type: ignore

        return genai_errors.APIError
    except ImportError:
        class _MissingAPIError(Exception):
            pass

        return _MissingAPIError


def _is_transient_error(exc: Exception) -> bool:
    """Identify transient rate-limit, 5xx, connection, or timeout errors safe to retry."""
    if isinstance(exc, (TimeoutError, ConnectionError, httpx.TimeoutException, httpx.TransportError)):
        return True
    exc_type = type(exc).__name__.lower()
    if any(tok in exc_type for tok in ("readtimeout", "connecttimeout", "pooltimeout", "writetimeout", "connecterror", "timeout", "servererror")):
        return True
    code = getattr(exc, "code", None)
    if isinstance(code, int) and code in TRANSIENT_HTTP_CODES:
        return True
    msg = str(exc).lower()
    return any(
        token in msg
        for token in ("429", "resource_exhausted", "500", "502", "503", "504", "timed out", "timeout", "unavailable")
    )


def _is_tools_schema_rejection(exc: Exception) -> bool:
    """Detect when Gemini rejects combining tools (google_search) with JSON response_schema."""
    code = getattr(exc, "code", None)
    msg = str(exc).lower()
    if isinstance(exc, (ValueError, TypeError)) and ("tool" in msg or "search" in msg or "schema" in msg):
        return True
    if code == 400 or "invalid_argument" in msg:
        return any(kw in msg for kw in ("tool", "search", "grounding", "response_schema", "mime_type"))
    return False


def _strip_json_fences(raw_text: str) -> str:
    text = raw_text.strip()
    if text.startswith("```"):
        text = text.strip("`").strip()
        if text.lower().startswith("json"):
            text = text[4:].strip()
    return text


class GeminiProvider(LLMProvider):
    """Google Gemini provider (`google-genai`) with timeout, backoff retries, and JSON repair."""

    def __init__(
        self,
        settings: StudioSettings,
        *,
        genai_client: Any = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.settings = settings
        self.is_demo = False
        self.last_grounding_dropped = False
        self.last_retries = 0
        self.last_model_used = settings.gemini_model
        self.last_input_tokens = None
        self.last_output_tokens = None
        self.call_attempts_by_model: dict[str, int] = {}
        self._sleep = sleep_fn
        if genai_client is not None:
            self._client = genai_client
        else:
            from google import genai  # type: ignore
            from google.genai import types  # type: ignore

            timeout_ms = max(1000, int(settings.llm_timeout_seconds * 1000))
            self._client = genai.Client(
                api_key=settings.gemini_api_key,
                http_options=types.HttpOptions(timeout=timeout_ms),
            )

    def _call_with_retry(self, fn: Callable[[], Any]) -> tuple[Any, int]:
        """Execute `fn()` with exponential backoff + jitter on transient errors."""
        max_retries = max(0, int(self.settings.llm_max_retries))
        base_delay = max(0.0, float(self.settings.llm_retry_base_delay))
        attempts = 0
        while True:
            try:
                return fn(), attempts
            except Exception as exc:
                if not _is_transient_error(exc) or attempts >= max_retries:
                    raise
                delay = min(30.0, base_delay * (2**attempts)) + random.uniform(0.0, 0.25 * max(base_delay, 0.1))
                attempts += 1
                logger.warning(
                    "Transient LLM error (%s); retrying (%d/%d) in %.2fs",
                    type(exc).__name__,
                    attempts,
                    max_retries,
                    delay,
                )
                self._sleep(delay)

    def _invoke_generate(
        self,
        *,
        model_name: str,
        system_prompt: str,
        contents: str,
        response_model: type[T],
        use_search: bool,
        max_output_tokens_override: int | None = None,
    ) -> tuple[Any, bool, int]:
        from google.genai import types  # type: ignore

        api_error_cls = _get_api_error_cls()
        out_cap = max_output_tokens_override if max_output_tokens_override is not None else self.settings.max_output_tokens
        config_kwargs: dict[str, Any] = {
            "system_instruction": system_prompt,
            "response_mime_type": "application/json",
            "response_schema": response_model,
            "temperature": 0.4,
            "max_output_tokens": max(256, int(out_cap)),
        }
        thinking_level = (self.settings.thinking_level or "").strip().upper()
        if thinking_level and thinking_level in {"MINIMAL", "LOW", "MEDIUM", "HIGH"}:
            config_kwargs["thinking_config"] = types.ThinkingConfig(
                thinking_level=types.ThinkingLevel(thinking_level)
            )
        using_search = bool(use_search and self.settings.enable_web_search)
        if using_search:
            config_kwargs["tools"] = [{"google_search": {}}]

        grounding_dropped = False
        pace = max(0.0, float(getattr(self.settings, "call_pace_seconds", 0.0)))
        if pace > 0.0:
            is_pro_or_rev = model_name in {self.settings.reviewer_model, self.settings.gemini_pro_model}
            effective_pace = max(13.0, pace * 2.0) if is_pro_or_rev else max(6.5, pace)
            self._sleep(effective_pace)

        def _call_counted() -> Any:
            self.call_attempts_by_model[model_name] = self.call_attempts_by_model.get(model_name, 0) + 1
            return self._client.models.generate_content(
                model=model_name,
                contents=contents,
                config=types.GenerateContentConfig(**config_kwargs),
            )

        try:
            response, retries = self._call_with_retry(_call_counted)
            return response, grounding_dropped, retries
        except (api_error_cls, ValueError, TypeError) as exc:
            if not using_search or not _is_tools_schema_rejection(exc):
                raise
            grounding_dropped = True
            logger.warning(
                "Google Search grounding dropped because model '%s' rejected tools + response_schema: %s",
                model_name,
                exc,
            )
            config_kwargs.pop("tools", None)
            response, retries = self._call_with_retry(_call_counted)
            return response, grounding_dropped, retries

    @staticmethod
    def _extract_tokens(response: Any, prompt: str) -> tuple[int, int | None, int | None]:
        usage = getattr(response, "usage_metadata", None)
        if usage is not None:
            prompt_tok = int(getattr(usage, "prompt_token_count", 0) or 0)
            cand_tok = int(getattr(usage, "candidates_token_count", 0) or 0)
            think_tok = int(getattr(usage, "thoughts_token_count", 0) or 0)
            out_tok = cand_tok + think_tok
            total = int(getattr(usage, "total_token_count", 0) or 0)
            if total > 0 or prompt_tok > 0 or out_tok > 0:
                resolved_total = total if total > 0 else (prompt_tok + out_tok)
                return resolved_total, (prompt_tok if prompt_tok > 0 else None), (out_tok if out_tok > 0 else None)
        est = max(400, len(prompt) // 4 + len(getattr(response, "text", "") or "") // 4)
        return est, None, None

    @staticmethod
    def _parse_response(response: Any, response_model: type[T]) -> T:
        parsed = getattr(response, "parsed", None)
        if isinstance(parsed, response_model):
            return parsed
        raw_text = _strip_json_fences(getattr(response, "text", "") or "")
        data = json.loads(raw_text)
        return response_model.model_validate(data)

    def generate_structured(
        self,
        *,
        role: str,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        use_search: bool = False,
        use_pro: bool = False,
        model_override: str | None = None,
        max_output_tokens_override: int | None = None,
    ) -> tuple[T, int]:
        model_name = model_override or (
            self.settings.gemini_pro_model if use_pro else self.settings.gemini_model
        )
        self.last_model_used = model_name
        response, dropped, retries = self._invoke_generate(
            model_name=model_name,
            system_prompt=system_prompt,
            contents=user_prompt,
            response_model=response_model,
            use_search=use_search,
            max_output_tokens_override=max_output_tokens_override,
        )
        total_tokens, in_tok, out_tok = self._extract_tokens(response, user_prompt)
        total_retries = retries

        try:
            result = self._parse_response(response, response_model)
            self.last_grounding_dropped = dropped
            self.last_retries = total_retries
            self.last_input_tokens = in_tok
            self.last_output_tokens = out_tok
            return result, total_tokens
        except (json.JSONDecodeError, ValidationError, TypeError) as first_err:
            logger.warning(
                "Invalid JSON/schema from %s (%s); performing 1 bounded repair retry.",
                role,
                first_err,
            )
            repair_prompt = (
                f"{user_prompt}\n\n"
                f"PREVIOUS_OUTPUT_VALIDATION_ERROR:\n{first_err}\n"
                "Return ONLY valid JSON matching the required schema."
            )
            repair_resp, dropped2, retries2 = self._invoke_generate(
                model_name=model_name,
                system_prompt=system_prompt,
                contents=repair_prompt,
                response_model=response_model,
                use_search=False,
                max_output_tokens_override=max_output_tokens_override,
            )
            r_tot, r_in, r_out = self._extract_tokens(repair_resp, repair_prompt)
            total_tokens += r_tot
            total_retries += 1 + retries2
            self.last_grounding_dropped = dropped or dropped2
            self.last_retries = total_retries
            self.last_input_tokens = (in_tok + r_in) if (in_tok is not None and r_in is not None) else None
            self.last_output_tokens = (out_tok + r_out) if (out_tok is not None and r_out is not None) else None
            try:
                return self._parse_response(repair_resp, response_model), total_tokens
            except (json.JSONDecodeError, ValidationError, TypeError) as second_err:
                raise LLMResponseFormatError(
                    f"Model '{model_name}' returned invalid JSON for role '{role}' after repair retry: {second_err}"
                ) from second_err

    def embed_texts(self, texts: list[str]) -> list[list[float]] | None:
        if not texts:
            return None
        api_error_cls = _get_api_error_cls()
        try:
            result, _ = self._call_with_retry(
                lambda: self._client.models.embed_content(
                    model=self.settings.gemini_embed_model,
                    contents=texts,
                )
            )
            embeddings = [list(e.values) for e in (result.embeddings or [])]
            return embeddings if len(embeddings) == len(texts) else None
        except (api_error_cls, TimeoutError, ConnectionError, httpx.TimeoutException, httpx.TransportError, ValueError) as exc:
            logger.warning("Gemini embeddings unavailable (%s); falling back to TF-IDF.", exc)
            return None

    def generate_image(self, prompt: str, output_path: Path) -> str:
        if not self.settings.enable_image_generation:
            return ""
        from google.genai import types  # type: ignore

        api_error_cls = _get_api_error_cls()
        try:
            result, _ = self._call_with_retry(
                lambda: self._client.models.generate_content(
                    model=self.settings.gemini_image_model,
                    contents=prompt,
                    config=types.GenerateContentConfig(response_modalities=["IMAGE"]),
                )
            )
            candidates = getattr(result, "candidates", None) or []
            for cand in candidates:
                parts = getattr(getattr(cand, "content", None), "parts", None) or []
                for part in parts:
                    inline = getattr(part, "inline_data", None)
                    if inline and getattr(inline, "data", None):
                        output_path.parent.mkdir(parents=True, exist_ok=True)
                        output_path.write_bytes(inline.data)
                        return str(output_path)
        except (
            api_error_cls,
            TimeoutError,
            ConnectionError,
            httpx.TimeoutException,
            httpx.TransportError,
            ValueError,
            OSError,
        ) as exc:
            logger.warning("Image generation failed (%s); continuing with prompt spec only.", exc)
            return ""
        return ""


ProviderFactory = Callable[[StudioSettings], LLMProvider]

PROVIDER_REGISTRY: dict[str, ProviderFactory] = {
    "mock": MockDemoProvider,
    "gemini": GeminiProvider,
}


def register_llm_provider(name: str, factory: ProviderFactory) -> None:
    """Register an additional LLMProvider implementation by config name."""
    PROVIDER_REGISTRY[name.strip().lower()] = factory


def create_llm_provider(settings: StudioSettings) -> LLMProvider:
    """Instantiate the configured LLMProvider (respecting Demo/Mock fallback)."""
    if settings.use_demo_mode():
        return MockDemoProvider(settings)
    key = settings.llm_provider.strip().lower()
    factory = PROVIDER_REGISTRY.get(key)
    if factory is None:
        supported = ", ".join(sorted(PROVIDER_REGISTRY))
        raise ValueError(f"Unsupported LLM_PROVIDER '{key}'. Registered providers: {supported}")
    return factory(settings)


class StudioLLMClient:
    """Facade wrapping an LLMProvider so agents share a consistent call surface."""

    def __init__(self, settings: StudioSettings, provider: LLMProvider | None = None) -> None:
        self.settings = settings
        self.provider: LLMProvider = provider if provider is not None else create_llm_provider(settings)

    @property
    def is_demo(self) -> bool:
        """Return True if operating via the offline mock provider."""
        return self.provider.is_demo

    @property
    def last_grounding_dropped(self) -> bool:
        """Return True if the last search-enabled call had to drop Google Search grounding."""
        return self.provider.last_grounding_dropped

    @property
    def last_retries(self) -> int:
        """Return retry count from the most recent structured generation call."""
        return self.provider.last_retries

    @property
    def last_model_used(self) -> str:
        """Return model name (or 'mock') used in the most recent call."""
        return self.provider.last_model_used or ("mock" if self.is_demo else self.settings.gemini_model)

    @property
    def last_input_tokens(self) -> int | None:
        """Return input token count from the most recent structured generation call."""
        return self.provider.last_input_tokens

    @property
    def last_output_tokens(self) -> int | None:
        """Return output token count (including thinking tokens) from the most recent call."""
        return self.provider.last_output_tokens

    def generate_structured(
        self,
        *,
        role: str,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        use_search: bool = False,
        use_pro: bool = False,
        model_override: str | None = None,
        max_output_tokens_override: int | None = None,
    ) -> tuple[T, int]:
        """Delegate structured generation to the active LLMProvider."""
        return self.provider.generate_structured(
            role=role,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            response_model=response_model,
            use_search=use_search,
            use_pro=use_pro,
            model_override=model_override,
            max_output_tokens_override=max_output_tokens_override,
        )

    def embed_texts(self, texts: list[str]) -> list[list[float]] | None:
        """Delegate embeddings to the active LLMProvider."""
        return self.provider.embed_texts(texts)

    def generate_image(self, prompt: str, output_path: Path) -> str:
        """Delegate image generation to the active LLMProvider."""
        return self.provider.generate_image(prompt, output_path)
