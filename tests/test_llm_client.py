"""Tests for Milestone 2: LLMProvider interface, retries, JSON repair, and grounding_dropped."""

from __future__ import annotations

import logging
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from pydantic import BaseModel

from studio.agents.core import researcher_node
from studio.config import StudioSettings
from studio.llm.client import (
    GeminiProvider,
    LLMProvider,
    LLMResponseFormatError,
    StudioLLMClient,
    create_llm_provider,
    register_llm_provider,
)
from studio.schemas import StudioState


class _MiniSchema(BaseModel):
    title: str
    score: int


def _fake_response(text: str, total_tokens: int = 123, parsed=None):
    return SimpleNamespace(
        text=text,
        parsed=parsed,
        usage_metadata=SimpleNamespace(total_token_count=total_tokens),
    )


class _TransientError(ConnectionError):
    def __init__(self, code: int, message: str = "rate limited") -> None:
        super().__init__(message)
        self.code = code


class _ToolsSchemaRejectedError(ValueError):
    def __init__(self) -> None:
        super().__init__("INVALID_ARGUMENT: google_search tool cannot be used with response_schema")
        self.code = 400


def test_gemini_provider_retries_transient_errors_with_backoff() -> None:
    calls = 0
    sleep_delays: list[float] = []

    class FakeModels:
        def generate_content(self, **_kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise _TransientError(429, "429 RESOURCE_EXHAUSTED")
            if calls == 2:
                raise httpx.ReadTimeout("request timed out")
            return _fake_response('{"title": "Recovered", "score": 9}', total_tokens=321)

    settings = StudioSettings(
        gemini_api_key="dummy-key",
        llm_max_retries=3,
        llm_retry_base_delay=0.5,
    )
    provider = GeminiProvider(
        settings,
        genai_client=SimpleNamespace(models=FakeModels()),
        sleep_fn=sleep_delays.append,
    )
    result, tokens = provider.generate_structured(
        role="writer",
        system_prompt="sys",
        user_prompt="usr",
        response_model=_MiniSchema,
    )
    assert result.title == "Recovered"
    assert result.score == 9
    assert tokens == 321
    assert calls == 3
    assert provider.last_retries == 2
    assert len(sleep_delays) == 2
    assert sleep_delays[1] > sleep_delays[0]


def test_gemini_provider_bounded_json_repair_retry() -> None:
    prompts_seen: list[str] = []

    class FakeModels:
        def generate_content(self, *, contents: str, **_kwargs):
            prompts_seen.append(contents)
            if len(prompts_seen) == 1:
                # Missing required 'score' field -> ValidationError
                return _fake_response('{"title": "Missing score"}', total_tokens=100)
            return _fake_response('{"title": "Fixed", "score": 8}', total_tokens=120)

    settings = StudioSettings(gemini_api_key="dummy-key", llm_retry_base_delay=0.0)
    provider = GeminiProvider(
        settings,
        genai_client=SimpleNamespace(models=FakeModels()),
        sleep_fn=lambda _d: None,
    )
    result, tokens = provider.generate_structured(
        role="reviewer",
        system_prompt="sys",
        user_prompt="original prompt",
        response_model=_MiniSchema,
    )
    assert result.score == 8
    assert tokens == 220
    assert len(prompts_seen) == 2
    assert "PREVIOUS_OUTPUT_VALIDATION_ERROR" in prompts_seen[1]


def test_gemini_provider_raises_after_single_json_repair_failure() -> None:
    class FakeModels:
        def generate_content(self, **_kwargs):
            return _fake_response("not valid json at all", total_tokens=50)

    settings = StudioSettings(gemini_api_key="dummy-key", llm_retry_base_delay=0.0)
    provider = GeminiProvider(
        settings,
        genai_client=SimpleNamespace(models=FakeModels()),
        sleep_fn=lambda _d: None,
    )
    with pytest.raises(LLMResponseFormatError):
        provider.generate_structured(
            role="writer",
            system_prompt="sys",
            user_prompt="usr",
            response_model=_MiniSchema,
        )


def test_grounding_dropped_recorded_and_propagated_by_researcher(caplog: pytest.LogCaptureFixture) -> None:
    seen_configs: list[dict] = []

    class FakeModels:
        def generate_content(self, *, config, **_kwargs):
            seen_configs.append(dict(config.model_dump(exclude_none=True)))
            if getattr(config, "tools", None):
                raise _ToolsSchemaRejectedError()
            return _fake_response(
                '{"summary": "Ok", "trends": [], "competitor_angles": [], "facts": [], "rag_voice_snippets": []}',
                total_tokens=200,
            )

    settings = StudioSettings(
        gemini_api_key="dummy-key",
        enable_web_search=True,
        tavily_api_key="",
        llm_retry_base_delay=0.0,
    )
    provider = GeminiProvider(
        settings,
        genai_client=SimpleNamespace(models=FakeModels()),
        sleep_fn=lambda _d: None,
    )
    client = StudioLLMClient(settings, provider=provider)
    state: StudioState = {
        "run_id": "run_gd",
        "brief": "Test grounding drop",
        "pack_id": "creator",
        "profile_id": "aarav_ahmedabad",
        "manager_plan": {"ideation_options": [{"idea_id": "i1", "title": "Phone test"}]},
        "selected_idea_id": "i1",
        "tokens_used": 0,
        "agent_logs": [],
    }
    with caplog.at_level(logging.WARNING):
        out = researcher_node(state, client, settings)

    assert len(seen_configs) == 2
    assert out["grounding_dropped"] is True
    assert out["research_notes"]["grounding_dropped"] is True
    assert any("grounding dropped" in rec.message.lower() for rec in caplog.records)


def test_custom_llm_provider_selectable_by_config() -> None:
    class SecondProvider(LLMProvider):
        def generate_structured(self, *, role, system_prompt, user_prompt, response_model, **_kwargs):
            return response_model.model_validate({"title": "FromSecond", "score": 10}), 42

        def embed_texts(self, texts: list[str]):
            return [[0.1, 0.2] for _ in texts]

        def generate_image(self, prompt: str, output_path: Path) -> str:
            return ""

    register_llm_provider("custom_test", lambda _s: SecondProvider())
    settings = StudioSettings(llm_provider="custom_test", demo_mode=False)
    provider = create_llm_provider(settings)
    client = StudioLLMClient(settings, provider=provider)
    res, tok = client.generate_structured(
        role="writer",
        system_prompt="s",
        user_prompt="u",
        response_model=_MiniSchema,
    )
    assert res.title == "FromSecond"
    assert tok == 42


def test_gemini_provider_paces_calls_for_rate_limits() -> None:
    sleep_delays: list[float] = []

    class FakeModels:
        def generate_content(self, **_kwargs):
            return _fake_response('{"title": "Paced", "score": 9}', total_tokens=100)

    settings = StudioSettings(
        gemini_api_key="dummy-key",
        gemini_model="gemini-3.5-flash-lite",
        reviewer_model="gemini-4-hydrogen",
        call_pace_seconds=5.0,
    )
    provider = GeminiProvider(
        settings,
        genai_client=SimpleNamespace(models=FakeModels()),
        sleep_fn=sleep_delays.append,
    )
    provider.generate_structured(
        role="writer",
        system_prompt="s",
        user_prompt="u",
        response_model=_MiniSchema,
    )
    provider.generate_structured(
        role="reviewer",
        system_prompt="s",
        user_prompt="u",
        response_model=_MiniSchema,
        model_override="gemini-4-hydrogen",
    )
    assert sleep_delays == [6.5, 13.0]
    assert provider.call_attempts_by_model == {
        "gemini-3.5-flash-lite": 1,
        "gemini-4-hydrogen": 1,
    }


def test_gemini_provider_retries_third_party_read_timeout() -> None:
    class ReadTimeout(Exception):
        pass

    attempts = 0

    class FlakyTimeoutModels:
        def generate_content(self, **_kwargs):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise ReadTimeout("The read operation timed out")
            return _fake_response('{"title": "Recovered", "score": 8}', total_tokens=90)

    settings = StudioSettings(gemini_api_key="dummy-key", llm_max_retries=2, llm_retry_base_delay=0.0)
    provider = GeminiProvider(
        settings,
        genai_client=SimpleNamespace(models=FlakyTimeoutModels()),
        sleep_fn=lambda _d: None,
    )
    res, tok = provider.generate_structured(
        role="reviewer",
        system_prompt="s",
        user_prompt="u",
        response_model=_MiniSchema,
    )
    assert res.title == "Recovered"
    assert tok == 90
    assert attempts == 2
