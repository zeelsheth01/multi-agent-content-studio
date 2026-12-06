"""Tests for Milestone 5: /evals dataset, single-pass vs full-loop runner, and MOCK safeguards."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from evals.run_evals import DEFAULT_BRIEFS_PATH, estimate_live_budget, load_briefs, run_eval_suite
from studio.config import StudioSettings


def test_briefs_dataset_has_20_briefs_across_all_packs_and_languages() -> None:
    briefs = load_briefs(DEFAULT_BRIEFS_PATH)
    assert len(briefs) == 20
    packs = {b["pack_id"] for b in briefs}
    assert packs == {"creator", "small_business", "education", "real_estate", "agency"}
    hinglish = [b for b in briefs if b["language"] == "Hinglish"]
    gujarati = [b for b in briefs if b["language"] == "Gujarati"]
    assert len(hinglish) == 5
    assert len(gujarati) == 2


def test_human_ratings_template_has_10_samples() -> None:
    ratings_path = Path(__file__).resolve().parent.parent / "evals" / "human_ratings.csv"
    with ratings_path.open("r", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 10
    assert {"accuracy_1_to_5", "clarity_1_to_5", "tone_1_to_5", "originality_1_to_5", "cta_1_to_5"}.issubset(
        set(rows[0].keys())
    )


def test_demo_eval_refuses_to_write_main_live_table(tmp_path: Path) -> None:
    with pytest.raises(PermissionError, match="Refusing to write"):
        run_eval_suite(mode="demo", results_dir=tmp_path, limit=1, write_main_table=True)


def test_live_eval_fails_fast_without_api_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY is required"):
        run_eval_suite(mode="live", results_dir=tmp_path, limit=1)


def test_demo_eval_runs_single_pass_vs_full_loop_and_labels_mock(tmp_path: Path) -> None:
    csv_path, md_path, rows = run_eval_suite(mode="demo", results_dir=tmp_path, limit=2)
    assert csv_path.name.startswith("MOCK_")
    assert md_path.name.startswith("MOCK_")
    assert len(rows) == 4  # 2 briefs * 2 configs
    assert all(r["mode"] == "MOCK" for r in rows)

    single = [r for r in rows if r["config"] == "single_pass"]
    full = [r for r in rows if r["config"] == "full_loop"]
    assert all(r["revisions_used"] == 1 for r in single)
    assert all(r["reviewer_score"] == 7 for r in single)
    assert all(r["revisions_used"] == 2 for r in full)
    assert all(r["reviewer_score"] == 9 for r in full)
    assert "MOCK" in md_path.read_text(encoding="utf-8")


def test_eval_reproducibility_metadata_blind_sheet_and_worst_case_estimate(tmp_path: Path) -> None:
    import json

    sheet = tmp_path / "rating_sheet.md"
    key = tmp_path / "rating_key.json"
    csv_path, md_path, rows = run_eval_suite(
        mode="demo",
        results_dir=tmp_path,
        brief_ids=["cr_01_en", "ed_02_hinglish", "sb_03_guj"],
        write_blind_sheet=True,
        blind_sheet_path=sheet,
        blind_key_path=key,
    )
    assert len(rows) == 6
    assert {"writer_model", "reviewer_model", "embed_model", "sdk_version", "run_date_utc", "grounding_dropped"}.issubset(
        set(rows[0].keys())
    )
    sheet_text = sheet.read_text(encoding="utf-8")
    assert "Sample A" in sheet_text
    # Blind sheet must NEVER leak scores, ratios, or config hints
    assert "single_pass" not in sheet_text
    assert "full_loop" not in sheet_text
    assert "reviewer_score" not in sheet_text
    assert "traceable_fact_ratio" not in sheet_text

    key_data = json.loads(key.read_text(encoding="utf-8"))
    assert len(key_data) == 6
    assert {item["config"] for item in key_data} == {"single_pass", "full_loop"}

    est = estimate_live_budget(3, StudioSettings())
    assert est["worst_case"]["estimated_cost_usd"] > est["expected"]["estimated_cost_usd"]
    assert est["max_output_tokens_cap"] == 2048


def test_eval_suite_incremental_checkpoint_and_resume(tmp_path: Path) -> None:
    cp_file = tmp_path / "cp.json"
    # First run 1 brief -> writes 2 rows to checkpoint
    run_eval_suite(
        mode="demo",
        results_dir=tmp_path,
        brief_ids=["cr_01_en"],
        checkpoint_path=cp_file,
    )
    assert cp_file.exists()

    # Resume with 2 briefs -> cr_01_en skipped, only ed_02_hinglish executed -> total 4 rows
    _csv, _md, rows = run_eval_suite(
        mode="demo",
        results_dir=tmp_path,
        brief_ids=["cr_01_en", "ed_02_hinglish"],
        resume=True,
        checkpoint_path=cp_file,
    )
    assert len(rows) == 4
    assert [r["brief_id"] for r in rows] == ["cr_01_en", "cr_01_en", "ed_02_hinglish", "ed_02_hinglish"]


def test_eval_suite_disabled_web_search_configs_and_hydrogen_cap(tmp_path: Path, monkeypatch) -> None:
    from evals import run_evals

    def _mock_settings(**kw: object) -> StudioSettings:
        kw.setdefault("gemini_api_key", "test-key")
        kw.setdefault("gemini_model", "gemini-3.5-flash-lite")
        kw.setdefault("gemini_pro_model", "gemini-4-hydrogen")
        kw.setdefault("reviewer_model", "gemini-4-hydrogen")
        kw.setdefault("gemini_embed_model", "gemini-embedding-001")
        return StudioSettings(**kw)  # type: ignore[arg-type]

    monkeypatch.setattr(run_evals, "StudioSettings", _mock_settings)

    def _fake_run_core_ideation(*, brief: str, pack_id: str, profile_id: str, settings: StudioSettings, **kwargs):
        assert settings.enable_web_search is False
        return {
            "reviewer_result": {"score": 8, "rubric": {"tone_match": 8}},
            "fact_check_report": {
                "traceable_fact_ratio": 0.9,
                "edited_title": f"Title {pack_id}",
                "edited_body": f"Body for {brief}",
                "edited_caption": "Caption",
                "edited_cta": "Comment below #ad",
            },
            "research_notes": {"facts": []},
            "agent_telemetry": [
                {"agent": "writer", "model": settings.gemini_model, "retries": 0, "estimated_cost_usd": 0.001},
                {"agent": "reviewer", "model": settings.reviewer_model, "retries": 1, "estimated_cost_usd": 0.002},
            ],
            "grounding_dropped": False,
            "score_history": [8],
            "tokens_used": 500,
        }

    monkeypatch.setattr(run_evals, "run_core_ideation", _fake_run_core_ideation)

    cp_file = tmp_path / "live_cp.json"
    sheet = tmp_path / "rating_sheet.md"
    key = tmp_path / "rating_key.json"
    # Reviewer took 1 + 1 retry = 2 Hydrogen calls on first brief; max_hydrogen_calls=2 stops before second brief.
    with pytest.raises(RuntimeError, match="daily Hydrogen cap"):
        run_evals.run_eval_suite(
            mode="live",
            results_dir=tmp_path,
            brief_ids=["cr_01_en", "ed_02_hinglish"],
            configs_to_run=["single_pass"],
            web_search_enabled=False,
            max_hydrogen_calls=2,
            write_blind_sheet=True,
            blind_sheet_path=sheet,
            blind_key_path=key,
            pace_seconds=0.0,
            checkpoint_path=cp_file,
        )

    csv_files = list(tmp_path.glob("LIVE_*.csv"))
    md_files = list(tmp_path.glob("LIVE_*_summary.md"))
    assert len(csv_files) == 1
    assert len(md_files) == 1
    csv_text = csv_files[0].read_text(encoding="utf-8")
    md_text = md_files[0].read_text(encoding="utf-8")
    sheet_text = sheet.read_text(encoding="utf-8")
    assert "web_search_enabled" in csv_text
    assert ",false," in csv_text
    assert "LIVE · web search/grounding DISABLED" in md_text
    assert "onboarding and RAG facts only" in md_text
    assert "LIVE · web search/grounding DISABLED" in sheet_text
    assert "single_pass" not in sheet_text

