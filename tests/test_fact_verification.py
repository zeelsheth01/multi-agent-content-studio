"""Tests for Milestone 4 & Milestone C: claim-level verification, Unicode support, and verification gate."""

from __future__ import annotations

from studio.agents.core import editor_node, publisher_node, reviewer_node
from studio.config import StudioSettings
from studio.schemas import FactCheckReport, ReviewerResult, ReviewerRubric, StudioState
from studio.tools.web_search import extract_draft_claims, fuzzy_claim_match, verify_citations


def test_fuzzy_claim_match_checks_numbers_and_text() -> None:
    page = "Survey findings show 68% of young buyers prioritize real battery endurance and in-box chargers."
    assert fuzzy_claim_match("68% of young buyers prioritize real battery endurance", page) >= 0.70
    assert fuzzy_claim_match("92% of buyers want 200MP cameras", page) < 0.35


def test_unicode_hindi_and_gujarati_claim_matching() -> None:
    hindi_page = "ताज़ा सर्वे के अनुसार 68% भारतीय खरीदार 20,000 रुपये से कम बजट में असली बैटरी बैकअप चाहते हैं।"
    hindi_claim = "68% भारतीय खरीदार 20,000 रुपये से कम बजट में बैटरी बैकअप चाहते हैं"
    assert fuzzy_claim_match(hindi_claim, hindi_page) >= 0.70

    guj_page = "અમદાવાદ રિસર્ચ મુજબ 68% યુવા ગ્રાહકો 20,000 રૂપિયાથી ઓછા બજેટમાં મોટી બેટરી પસંદ કરે છે."
    guj_claim = "68% યુવા ગ્રાહકો 20,000 રૂપિયાથી ઓછા બજેટમાં મોટી બેટરી પસંદ કરે છે"
    assert fuzzy_claim_match(guj_claim, guj_page) >= 0.75

    def fake_unicode_fetcher(url: str):
        if "hindi" in url:
            return 200, hindi_page, ""
        return 200, guj_page, ""

    facts = [
        {"fact_id": "F1", "claim": hindi_claim, "source_url": "https://example.in/hindi"},
        {"fact_id": "F2", "claim": guj_claim, "source_url": "https://example.in/gujarati"},
    ]
    body = f"{hindi_claim} [F1]. {guj_claim} [F2]."
    verifications, ratio, issues, _ = verify_citations(
        facts,
        edited_body=body,
        allow_network=True,
        fetcher=fake_unicode_fetcher,
    )
    assert ratio == 1.0
    assert issues == []
    assert all(v["status"] == "verified" for v in verifications)


def test_extract_draft_claims_and_catch_uncited_invented_stat() -> None:
    facts = [
        {
            "fact_id": "F1",
            "claim": "68% of buyers prioritize battery endurance.",
            "source_url": "https://valid.example/report",
        }
    ]
    edited_body = (
        "### [00:00 - 00:25] Hook\n"
        "According to surveys, 68% of buyers prioritize battery endurance [F1].\n"
        "Surprisingly, 94% of reviewers say Phone Z charges in 5 minutes for Rs 14,999 in 2026.\n"
    )
    extracted = extract_draft_claims(edited_body, facts)
    assert len(extracted) == 2
    assert extracted[0]["is_uncited_factual"] is False
    assert extracted[1]["is_uncited_factual"] is True
    assert {"percentage", "price", "date"}.issubset(set(extracted[1]["categories"]))

    def fake_fetcher(_url: str):
        return 200, "68% of buyers prioritize battery endurance.", ""

    verifications, ratio, issues, mode = verify_citations(
        facts,
        edited_body=edited_body,
        allow_network=True,
        fetcher=fake_fetcher,
    )
    assert mode == "deterministic_url_check"
    assert ratio == 0.5
    assert verifications[0]["status"] == "verified"
    assert verifications[1]["status"] == "unverified"
    assert verifications[1]["matched_fact_id"] == "UNCITED"
    assert any("Uncited factual claim" in issue for issue in issues)


def test_distorted_f1_citation_is_caught_even_when_url_is_200() -> None:
    facts = [
        {
            "fact_id": "F1",
            "claim": "68% of buyers prioritize battery endurance.",
            "source_url": "https://valid.example/report",
        }
    ]
    # Writer cites [F1] while distorting the number and subject
    distorted_body = "Actually 99% of gamers prefer 200MP cameras over storage [F1]."

    def fake_fetcher(_url: str):
        return 200, "68% of buyers prioritize battery endurance.", ""

    verifications, ratio, issues, _ = verify_citations(
        facts,
        edited_body=distorted_body,
        allow_network=True,
        fetcher=fake_fetcher,
    )
    assert ratio == 0.0
    assert verifications[0]["status"] == "unverified"
    assert any("Distorted citation [F1]" in issue for issue in issues)


def test_mock_facts_never_count_as_verified() -> None:
    facts = [{"fact_id": "F1", "claim": "68% of buyers want battery.", "source_url": "https://example.org/mock"}]
    verifications, ratio, _issues, mode = verify_citations(
        facts,
        edited_body="68% of buyers want battery [F1].",
        allow_network=False,
    )
    assert mode == "mock_skipped"
    assert ratio == 0.0
    assert verifications[0]["status"] == "mock_skipped"


def test_editor_node_overrides_llm_self_reported_traceable_ratio() -> None:
    class InflatingEditorLLM:
        settings = StudioSettings(gemini_api_key="dummy", demo_mode=False)
        is_demo = False
        last_model_used = "gemini-3.5-flash-lite"
        last_retries = 0

        def generate_structured(self, **_kwargs):
            return (
                FactCheckReport(
                    edited_title="Title",
                    edited_body="Battery capacity is 6000mAh silicon-carbon [F1]. Fake price Rs 5,000 [F2].",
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
            "body": "Battery capacity is 6000mAh silicon-carbon [F1]. Fake price Rs 5,000 [F2].",
            "cited_fact_ids": ["F1", "F2"],
        },
    }
    out = editor_node(state, InflatingEditorLLM(), citation_fetcher=fake_fetcher)  # type: ignore[arg-type]
    report = out["fact_check_report"]
    assert report["traceable_fact_ratio"] == 0.5
    assert report["verification_mode"] == "deterministic_url_check"
    assert len(report["flagged_issues"]) == 1


def test_reviewer_gate_rejects_below_threshold_and_publisher_blocks_publish(tmp_path) -> None:
    seen_model_override: list[str | None] = []

    class HighScoringReviewerLLM:
        settings = StudioSettings(
            gemini_api_key="dummy",
            gemini_model="gemini-3.5-flash-lite",
            reviewer_model="gemini-4-hydrogen",
            min_traceable_fact_ratio=0.80,
        )
        is_demo = False
        last_model_used = "gemini-4-hydrogen"
        last_retries = 0

        def generate_structured(self, *, model_override=None, **_kwargs):
            seen_model_override.append(model_override)
            # LLM tries to give 9/10, but verification gate must reject because ratio is 0.40 < 0.80
            return (
                ReviewerResult(
                    score=9,
                    rubric=ReviewerRubric(accuracy=9, clarity=9, tone_match=9, originality=9, cta_strength=9),
                    issues=[],
                    instructions="Looks solid.",
                    compliance_passed=True,
                ),
                150,
            )

    state: StudioState = {
        "run_id": "r_gate_fail",
        "brief": "Test",
        "pack_id": "creator",
        "profile_id": "aarav_ahmedabad",
        "revision_round": 0,
        "pass_threshold": 8,
        "tokens_used": 0,
        "require_human_checkpoints": False,
        "score_history": [],
        "agent_logs": [],
        "agent_telemetry": [],
        "fact_check_report": {
            "edited_title": "T",
            "edited_body": "99% invented stat.",
            "traceable_fact_ratio": 0.40,
            "verification_mode": "deterministic_url_check",
            "verifications": [
                {
                    "claim": "99% invented stat.",
                    "status": "unverified",
                    "matched_fact_id": "UNCITED",
                    "note": "Uncited numeric/factual sentence in draft.",
                }
            ],
            "flagged_issues": ["Uncited factual claim: 99% invented stat."],
        },
    }
    rev_out = reviewer_node(state, HighScoringReviewerLLM())  # type: ignore[arg-type]
    assert seen_model_override == ["gemini-4-hydrogen"]
    rev = rev_out["reviewer_result"]
    assert rev["verification_gate_passed"] is False
    assert rev["approved"] is False
    assert "99% invented stat." in rev["instructions"]
    assert rev_out["revision_round"] == 1

    # If max revisions exhausted and gate still failed, Publisher must block ready_for_publish
    state.update(rev_out)  # type: ignore[arg-type]
    pub_out = publisher_node(state)
    pub = pub_out["publisher_output"]
    assert pub["ready_for_publish"] is False
    assert pub["verification_gate_blocked"] is True
    assert pub_out["checkpoint_stage"] == "verification_failed"
