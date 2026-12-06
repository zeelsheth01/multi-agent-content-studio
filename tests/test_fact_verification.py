"""Tests for Milestone 4: deterministic URL/claim verification and separate REVIEWER_MODEL."""

from __future__ import annotations

from studio.agents.core import editor_node, reviewer_node
from studio.config import StudioSettings
from studio.schemas import FactCheckReport, ReviewerResult, ReviewerRubric, StudioState
from studio.tools.web_search import fuzzy_claim_match, verify_citations


def test_fuzzy_claim_match_checks_numbers_and_text() -> None:
    page = "Survey findings show 68% of young buyers prioritize real battery endurance and in-box chargers."
    assert fuzzy_claim_match("68% of young buyers prioritize real battery endurance", page) >= 0.70
    assert fuzzy_claim_match("92% of buyers want 200MP cameras", page) < 0.35


def test_verify_citations_scores_http_status_and_claim_presence() -> None:
    facts = [
        {
            "fact_id": "F1",
            "claim": "68% of Indian buyers prioritize battery endurance.",
            "source_url": "https://good.example/report",
        },
        {
            "fact_id": "F2",
            "claim": "Phone X costs Rs 14,999 with 80W charging.",
            "source_url": "https://missing.example/404",
        },
        {
            "fact_id": "F3",
            "claim": "99% battery retention after 2000 cycles.",
            "source_url": "https://mismatch.example/article",
        },
    ]

    def fake_fetcher(url: str):
        if "good.example" in url:
            return 200, "According to our 2026 study, 68% of Indian buyers prioritize battery endurance over megapixels.", ""
        if "missing.example" in url:
            return 404, "", ""
        return 200, "Unrelated cooking recipe with zero smartphone benchmarks.", ""

    verifications, ratio, issues, mode = verify_citations(
        facts,
        cited_fact_ids=["F1", "F2", "F3"],
        allow_network=True,
        fetcher=fake_fetcher,
    )
    assert mode == "deterministic_url_check"
    assert round(ratio, 2) == 0.33
    assert len(verifications) == 3
    assert verifications[0]["status"] == "verified"
    assert verifications[0]["http_status"] == 200
    assert verifications[1]["status"] == "unverified"
    assert verifications[1]["http_status"] == 404
    assert verifications[2]["status"] == "unverified"
    assert len(issues) == 2


def test_editor_node_overrides_llm_self_reported_traceable_ratio() -> None:
    class InflatingEditorLLM:
        settings = StudioSettings(gemini_api_key="dummy", demo_mode=False)
        is_demo = False
        last_model_used = "gemini-2.5-flash"
        last_retries = 0

        def generate_structured(self, **_kwargs):
            # LLM falsely self-reports 1.0 even though one URL fails verification
            return (
                FactCheckReport(
                    edited_title="Title",
                    edited_body="Body [F1] [F2]",
                    edited_caption="Cap",
                    edited_cta="CTA",
                    changes_made=["Polished"],
                    traceable_fact_ratio=1.0,
                ),
                120,
            )

    def fake_fetcher(url: str):
        if "valid.example" in url:
            return 200, "Battery capacity is 6000mAh silicon-carbon.", ""
        return 500, "", ""

    state: StudioState = {
        "run_id": "r_fact",
        "brief": "Test",
        "pack_id": "creator",
        "profile_id": "aarav_ahmedabad",
        "revision_round": 0,
        "tokens_used": 0,
        "agent_logs": [],
        "agent_telemetry": [],
        "research_notes": {
            "facts": [
                {"fact_id": "F1", "claim": "Battery capacity is 6000mAh silicon-carbon.", "source_url": "https://valid.example/1"},
                {"fact_id": "F2", "claim": "Fake price Rs 5,000.", "source_url": "https://broken.example/500"},
            ],
            "rag_voice_snippets": [],
        },
        "draft_content": {
            "title": "Draft",
            "body": "Body [F1] [F2]",
            "cited_fact_ids": ["F1", "F2"],
        },
    }
    out = editor_node(state, InflatingEditorLLM(), citation_fetcher=fake_fetcher)  # type: ignore[arg-type]
    report = out["fact_check_report"]
    assert report["traceable_fact_ratio"] == 0.5
    assert report["verification_mode"] == "deterministic_url_check"
    assert len(report["flagged_issues"]) == 1


def test_reviewer_node_uses_separate_reviewer_model() -> None:
    seen_model_override: list[str | None] = []

    class CaptureModelLLM:
        settings = StudioSettings(
            gemini_api_key="dummy",
            gemini_model="gemini-2.5-flash",
            reviewer_model="gemini-2.5-pro",
        )
        is_demo = False
        last_model_used = "gemini-2.5-pro"
        last_retries = 0

        def generate_structured(self, *, model_override=None, **_kwargs):
            seen_model_override.append(model_override)
            return (
                ReviewerResult(
                    score=9,
                    rubric=ReviewerRubric(accuracy=9, clarity=9, tone_match=9, originality=9, cta_strength=9),
                    issues=[],
                    instructions="Great",
                    compliance_passed=True,
                ),
                150,
            )

    state: StudioState = {
        "run_id": "r_rev",
        "brief": "Test",
        "pack_id": "creator",
        "profile_id": "aarav_ahmedabad",
        "revision_round": 0,
        "pass_threshold": 8,
        "tokens_used": 0,
        "score_history": [],
        "agent_logs": [],
        "agent_telemetry": [],
        "fact_check_report": {"edited_title": "T", "edited_body": "B", "traceable_fact_ratio": 1.0},
    }
    out = reviewer_node(state, CaptureModelLLM())  # type: ignore[arg-type]
    assert seen_model_override == ["gemini-2.5-pro"]
    assert out["agent_telemetry"][0]["model"] == "gemini-2.5-pro"
