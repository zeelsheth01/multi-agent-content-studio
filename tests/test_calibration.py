"""Tests for Milestone D: synthetic golden dataset validation and judge calibration math."""

from __future__ import annotations

import csv
from pathlib import Path

from evals.calibrate_judge import (
    GOLDEN_CASES_PATH,
    HUMAN_RATINGS_PATH,
    calibrate_against_human_ratings,
    cohens_kappa,
    load_golden_cases,
    mean_absolute_error,
    mean_bias,
    pass_fail_agreement,
    pearson_r,
    run_calibration_cli,
    spearman_rho,
)


def test_golden_cases_dataset_format_and_coverage() -> None:
    cases = load_golden_cases(GOLDEN_CASES_PATH)
    assert 12 <= len(cases) <= 15
    assert {c["pack_id"] for c in cases} == {"creator", "small_business", "education", "real_estate", "agency"}
    assert {"English", "Hinglish", "Gujarati"}.issubset({c["language"] for c in cases})
    assert {"known_good", "hallucinated_stat", "dead_url", "missing_ad", "weak_cta"}.issubset(
        {c["category"] for c in cases}
    )
    for case in cases:
        assert case["dataset_notice"] == "synthetic test cases, not human-validated"
        assert "human_reference_score" not in case
        assert "expected_min_traceable_ratio" in case
        assert "expected_compliance_passed" in case
        assert "expected_approved" in case


def test_human_ratings_template_remains_unfilled() -> None:
    with HUMAN_RATINGS_PATH.open("r", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 10
    assert all((r.get("overall_quality_1_to_5") or "").strip() == "" for r in rows)


def test_calibration_requires_at_least_10_human_ratings(tmp_path: Path) -> None:
    # 9 rated rows -> still not enough
    hr_path = tmp_path / "human_ratings.csv"
    with hr_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["brief_id", "config", "overall_quality_1_to_5", "publish_ready_yes_no"])
        for i in range(9):
            writer.writerow([f"b_{i}", "full_loop", "4", "yes"])

    res = calibrate_against_human_ratings(human_ratings_path=hr_path, results_dir=tmp_path)
    assert res["enough_ratings"] is False
    assert res["message"] == "not enough human ratings"


def test_calibration_math_matches_hand_computed_values(tmp_path: Path) -> None:
    # Hand-computed check:
    # xs = [2, 4, 6, 8], ys = [2, 4, 6, 8] -> pearson_r = 1.0, spearman_rho = 1.0, MAE = 0.0
    assert pearson_r([2.0, 4.0, 6.0, 8.0], [2.0, 4.0, 6.0, 8.0]) == 1.0
    assert pearson_r([1.0, 2.0, 3.0], [3.0, 2.0, 1.0]) == -1.0
    assert spearman_rho([10.0, 20.0, 20.0, 40.0], [1.0, 2.0, 2.0, 4.0]) == 1.0
    # MAE([9, 7, 8, 6], [8, 8, 6, 6]) = (1 + 1 + 2 + 0)/4 = 1.0
    assert mean_absolute_error([9.0, 7.0, 8.0, 6.0], [8.0, 8.0, 6.0, 6.0]) == 1.0
    # Bias([9, 7, 8, 6], [8, 8, 6, 6]) = (1 - 1 + 2 + 0)/4 = +0.5
    assert mean_bias([9.0, 7.0, 8.0, 6.0], [8.0, 8.0, 6.0, 6.0]) == 0.5

    # Cohen's kappa hand check:
    # judge = [T, T, F, F], human = [T, F, F, F] -> po = 0.75, p_j+ = 0.5, p_h+ = 0.25
    # pe = 0.5*0.25 + 0.5*0.75 = 0.50 -> kappa = (0.75 - 0.50) / (1 - 0.50) = 0.5
    jp = [True, True, False, False]
    hp = [True, False, False, False]
    assert pass_fail_agreement(jp, hp) == 0.75
    assert cohens_kappa(jp, hp) == 0.5

    # Full CSV join calibration with 10 samples
    hr_path = tmp_path / "human_ratings.csv"
    ev_path = tmp_path / "live_sample.csv"
    with hr_path.open("w", newline="", encoding="utf-8") as fh_h, ev_path.open("w", newline="", encoding="utf-8") as fh_e:
        hw = csv.writer(fh_h)
        ew = csv.writer(fh_e)
        hw.writerow(["brief_id", "config", "overall_quality_1_to_5", "publish_ready_yes_no"])
        ew.writerow(["brief_id", "config", "reviewer_score"])
        for i in range(10):
            h_score = 4 if i < 6 else 2  # scaled to 8 vs 4
            j_score = 9 if i < 6 else 5  # always +1 above human*2
            hw.writerow([f"b_{i}", "full_loop", str(h_score), "yes" if h_score >= 4 else "no"])
            ew.writerow([f"b_{i}", "full_loop", str(j_score)])

    cal = calibrate_against_human_ratings(human_ratings_path=hr_path, results_dir=tmp_path, eval_csv=ev_path)
    assert cal["enough_ratings"] is True
    assert cal["n"] == 10
    assert cal["pearson_r"] == 1.0
    assert cal["spearman_rho"] == 1.0
    assert cal["mae"] == 1.0
    assert cal["mean_bias"] == 1.0
    assert cal["pass_fail_agreement"] == 1.0
    assert cal["cohens_kappa"] == 1.0


def test_run_calibration_cli_demo_mode_offline(tmp_path: Path) -> None:
    report_path, golden_summary, human_cal = run_calibration_cli(
        mode="demo",
        golden_path=GOLDEN_CASES_PATH,
        human_ratings_path=HUMAN_RATINGS_PATH,
        results_dir=tmp_path,
    )
    assert report_path.exists()
    assert report_path.name.startswith("MOCK_calibration_")
    assert golden_summary["mode"] == "MOCK"
    assert golden_summary["n"] == 15
    # Deterministic verifier + compliance checks catch known_good, hallucinated_stat, dead_url, missing_ad
    assert golden_summary["verifier_compliance_matches"] >= 13
    assert human_cal["message"] == "not enough human ratings"

    md_text = report_path.read_text(encoding="utf-8")
    assert "synthetic test cases, not human-validated" in md_text
    assert "fewer than 30 samples" in md_text
    assert "n=15" in md_text
    assert "not enough human ratings" in md_text
