"""Tests for Milestone 3: per-agent telemetry, logs/runs.jsonl, and configurable per-model costs."""

from __future__ import annotations

import studio.config as studio_config
from studio.agents.core import _record_telemetry
from studio.config import StudioSettings
from studio.graph.workflow import run_core_ideation
from studio.metrics import load_metrics, load_runs_log
from studio.schemas import StudioState


def test_configurable_model_cost_estimation() -> None:
    settings = StudioSettings(
        model_costs_per_1m_tokens={
            "gemini-3.5-flash-lite": 1.40,
            "gemini-4-hydrogen": 4.50,
            "custom-model": 1.20,
            "mock": 0.0,
        },
        default_cost_per_1m_tokens=0.80,
    )
    assert settings.estimate_cost_usd("gemini-3.5-flash-lite", 1_000_000) == 1.40
    assert settings.estimate_cost_usd("gemini-4-hydrogen", 1_000_000) == 4.50
    assert settings.estimate_cost_usd("custom-model", 500_000) == 0.60
    assert settings.estimate_cost_usd("mock", 8_500) == 0.0
    assert settings.estimate_cost_usd("unknown-model", 1_000_000) == 0.80


def test_per_agent_telemetry_and_runs_jsonl_in_mock_mode() -> None:
    settings = StudioSettings(
        gemini_api_key="",
        demo_mode=True,
        max_revision_rounds=3,
        review_pass_threshold=8,
    )
    out = run_core_ideation(
        brief="Test observability telemetry across agents.",
        pack_id="creator",
        profile_id="aarav_ahmedabad",
        settings=settings,
        require_human_checkpoints=False,
    )

    telemetry = out.get("agent_telemetry") or []
    agents_seen = [item["agent"] for item in telemetry]
    # Round 1 + Round 2 (writer -> editor -> reviewer) plus manager, researcher, strategist, designer, publisher
    for expected in ("manager", "researcher", "strategist", "writer", "editor", "reviewer", "designer", "publisher"):
        assert expected in agents_seen
    assert agents_seen.count("writer") == 2
    assert all(item["mode"] == "mock" for item in telemetry)
    assert all(item["latency_ms"] >= 0.0 for item in telemetry)

    assert studio_config.RUNS_LOG_FILE.exists()
    logs = load_runs_log(limit=5)
    matching = [entry for entry in logs if entry.get("run_id") == out["run_id"]]
    assert len(matching) == 1
    assert matching[0]["mode"] == "MOCK"
    assert matching[0]["total_tokens"] == out["tokens_used"]
    assert len(matching[0]["agents"]) == len(telemetry)

    metrics = load_metrics()
    saved_metric = next(m for m in metrics if m.run_id == out["run_id"])
    assert len(saved_metric.agent_telemetry) == len(telemetry)


def test_record_telemetry_uses_live_model_cost_and_retries() -> None:
    class FakeLiveLLM:
        settings = StudioSettings(
            gemini_api_key="dummy",
            model_costs_per_1m_tokens={"gemini-4-hydrogen": 4.0},
        )
        is_demo = False
        last_model_used = "gemini-4-hydrogen"
        last_retries = 2

    state: StudioState = {"agent_telemetry": []}
    items = _record_telemetry(
        state,
        agent="reviewer",
        llm=FakeLiveLLM(),
        tokens=1000,
        elapsed_ms=125.4,
        round_number=2,
    )
    assert len(items) == 1
    assert items[0]["model"] == "gemini-4-hydrogen"
    assert items[0]["retries"] == 2
    assert items[0]["mode"] == "gemini"
    assert items[0]["estimated_cost_usd"] == 0.004
    assert items[0]["round_number"] == 2
