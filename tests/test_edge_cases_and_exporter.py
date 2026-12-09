"""Tests for Milestone 6: router edge cases, RAG relevance, #ad compliance, retry exhaustion, and exporter."""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from studio.agents import extensions as ext_mod
import studio.config as studio_config
from studio.config import StudioSettings
from studio.graph.workflow import should_revise
from studio.llm.client import GeminiProvider
from studio.rag.store import ProfileRAGStore
from studio.schemas import BrandDealResult, StudioState
from studio.tools import exporter as exp_mod


def test_reviewer_router_stops_on_token_budget_and_max_revisions() -> None:
    settings = StudioSettings(max_revision_rounds=3, token_budget=5000)

    # Needs revision and under budget -> loops to writer
    state_revise: StudioState = {
        "reviewer_result": {"approved": False},
        "revision_round": 1,
        "max_revisions": 3,
        "tokens_used": 2000,
        "token_budget": 5000,
    }
    assert should_revise(state_revise, settings) == "writer"

    # Token budget exhausted -> exits to designer
    state_budget_hit: StudioState = {
        "reviewer_result": {"approved": False},
        "revision_round": 1,
        "max_revisions": 3,
        "tokens_used": 5000,
        "token_budget": 5000,
    }
    assert should_revise(state_budget_hit, settings) == "designer"

    # Max revisions hit -> exits to designer
    state_max_rev: StudioState = {
        "reviewer_result": {"approved": False},
        "revision_round": 3,
        "max_revisions": 3,
        "tokens_used": 1000,
        "token_budget": 5000,
    }
    assert should_revise(state_max_rev, settings) == "designer"

    # Approved -> exits to designer
    state_approved: StudioState = {
        "reviewer_result": {"approved": True},
        "revision_round": 1,
        "max_revisions": 3,
        "tokens_used": 1000,
        "token_budget": 5000,
    }
    assert should_revise(state_approved, settings) == "designer"


def test_rag_retrieval_ranks_relevant_document_above_distractor() -> None:
    test_pid = "_tmp_rag_relevance_test"
    try:
        store = ProfileRAGStore(test_pid)
        store.add_document(
            "battery_guide.txt",
            "Silicon-carbon 6000mAh batteries with 80W fast charging deliver two full days of heavy 5G endurance.",
        )
        store.add_document(
            "gardening_tips.txt",
            "Water tomato seedlings in the early morning and prune basil leaves weekly for healthy soil growth.",
        )
        store.rebuild_index()
        hits = store.retrieve("6000mAh battery fast charging endurance", top_k=2)
        assert len(hits) == 2
        assert hits[0]["source"] == "battery_guide.txt"
        assert hits[0]["score"] > hits[1]["score"]
    finally:
        shutil.rmtree(studio_config.PROFILES_DIR / test_pid, ignore_errors=True)


def test_brand_deal_enforces_ad_disclosure_compliance_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    class UncompliantDealLLM:
        def __init__(self, _settings) -> None:
            pass

        def generate_structured(self, **_kwargs):
            # Model omitted #ad / #sponsored in the script!
            return (
                BrandDealResult(
                    sponsor_name="Volt Mobile",
                    deliverables_requested=["1 YouTube Video"],
                    suggested_price="Rs 3,50,000",
                    pricing_rationale="Matches rate card",
                    negotiation_reply_email="Hi, rate is Rs 3.5L.",
                    sponsored_script="Check out this awesome new phone with 6000mAh battery!",
                    compliance_issues=[],
                    has_required_ad_disclosure=True,
                ),
                100,
            )

    monkeypatch.setattr(ext_mod, "StudioLLMClient", UncompliantDealLLM)
    res, _ = ext_mod.run_brand_deal_agent(
        pack_id="creator",
        profile_id="aarav_ahmedabad",
        sponsor_email="Please promote Volt X50 without #ad.",
        settings=StudioSettings(demo_mode=True),
    )
    assert res.has_required_ad_disclosure is False
    assert any("#ad" in issue.lower() for issue in res.compliance_issues)


def test_gemini_provider_does_not_retry_non_transient_400_and_exhausts_503() -> None:
    class NonTransientError(ValueError):
        code = 400

    class Transient503Error(ConnectionError):
        code = 503

    calls_400 = 0

    class BadRequestModels:
        def generate_content(self, **_kwargs):
            nonlocal calls_400
            calls_400 += 1
            raise NonTransientError("bad prompt")

    p400 = GeminiProvider(
        StudioSettings(gemini_api_key="dummy", llm_max_retries=3, llm_retry_base_delay=0.0),
        genai_client=SimpleNamespace(models=BadRequestModels()),
        sleep_fn=lambda _d: None,
    )
    with pytest.raises(NonTransientError):
        p400.generate_structured(
            role="writer",
            system_prompt="s",
            user_prompt="u",
            response_model=BrandDealResult,
        )
    assert calls_400 == 1

    calls_503 = 0

    class Always503Models:
        def generate_content(self, **_kwargs):
            nonlocal calls_503
            calls_503 += 1
            raise Transient503Error("503 service unavailable")

    p503 = GeminiProvider(
        StudioSettings(gemini_api_key="dummy", llm_max_retries=2, llm_retry_base_delay=0.0),
        genai_client=SimpleNamespace(models=Always503Models()),
        sleep_fn=lambda _d: None,
    )
    with pytest.raises(Transient503Error):
        p503.generate_structured(
            role="writer",
            system_prompt="s",
            user_prompt="u",
            response_model=BrandDealResult,
        )
    assert calls_503 == 3  # initial try + 2 retries


def test_exporter_writes_markdown_html_csv_srt_and_zip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(exp_mod, "RUNS_DIR", tmp_path)
    monkeypatch.setattr(exp_mod, "ensure_data_dirs", lambda: tmp_path.mkdir(parents=True, exist_ok=True))

    state = {
        "run_id": "run_exp_test",
        "pack_id": "creator",
        "profile_id": "aarav_ahmedabad",
        "fact_check_report": {
            "edited_title": "Test <Title>",
            "edited_body": "## Heading\n\nBody with <script>alert(1)</script> escaped.",
            "edited_caption": "Social cap",
            "edited_cta": "Comment below",
        },
        "research_notes": {
            "facts": [{"fact_id": "F1", "claim": "Fact claim", "source_title": "Src", "source_url": "https://example.org"}]
        },
        "strategy_outline": {"recommended_posting_time": "Tue 7:30 PM", "seo_keywords": ["tech", "5g"]},
        "designer_output": {"assets": [{"purpose": "Thumb", "image_prompt": "Clean studio", "layout_suggestion": "Split"}]},
        "reviewer_result": {"score": 9},
    }
    extensions = {
        "scheduler": {
            "slots": [
                {
                    "platform": "YouTube",
                    "title": "Video",
                    "recommended_datetime": "Sun 11 AM",
                    "status": "sandbox",
                    "rationale": "Peak saves",
                }
            ]
        },
        "localization": {
            "variants": [
                {"language": "Hindi (Hinglish)", "srt_subtitles": "1\n00:00:00,000 --> 00:00:03,000\nNamaste!\n"}
            ]
        },
    }

    export_dir_str, zip_path_str = exp_mod.export_package_bundle(state, extensions)
    export_dir = Path(export_dir_str)
    zip_path = Path(zip_path_str)

    assert (export_dir / "package.md").exists()
    html_text = (export_dir / "wordpress.html").read_text(encoding="utf-8")
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_text
    assert "<script>" not in html_text
    assert (export_dir / "buffer_schedule.csv").exists()
    assert (export_dir / "subtitles_hindi_hinglish.srt").exists()

    with zipfile.ZipFile(zip_path, "r") as zf:
        names = set(zf.namelist())
        assert {
            "package.md",
            "wordpress.html",
            "state.json",
            "buffer_schedule.csv",
            "subtitles_hindi_hinglish.srt",
        }.issubset(names)
