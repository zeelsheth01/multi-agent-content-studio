"""Tests for Milestone 5: /evals dataset, single-pass vs full-loop runner, and MOCK safeguards."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from evals.run_evals import DEFAULT_BRIEFS_PATH, load_briefs, run_eval_suite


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
