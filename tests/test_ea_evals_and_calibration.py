"""Offline tests for Milestone 6 Part 2: EA briefs, golden validators, eval metrics, safeguards, and calibration."""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

import pytest

from evals.calibrate_judge import (
    GOLDEN_CASES_PATH,
    HUMAN_RATINGS_PATH,
    calibrate_against_human_ratings,
    cohens_kappa,
    format_calibration_markdown,
    load_golden_cases,
    mean_absolute_error,
    mean_bias,
    pass_fail_agreement,
    pearson_r,
    rescale_human_1_to_5,
    rescale_judge_1_to_10,
    run_golden_checks,
    spearman_rho,
)
from evals.run_evals import (
    DEFAULT_BRIEFS_PATH,
    compute_clarifying_question_pr,
    compute_needs_verification_rate,
    compute_run_metrics,
    estimate_ea_live_plan,
    extract_schema_truncation_events,
    load_briefs,
    run_eval_suite,
)
from studio.config import StudioSettings
from studio.ea.completeness import assess_brief_completeness
from studio.ea.schemas import (
    Application,
    ArchitectureModel,
    Assumption,
    Capability,
    DataEntity,
    DepartmentResponsibility,
    InfrastructureComponent,
    Requirement,
    SecurityControl,
)


def test_briefs_jsonl_dataset_structure_and_completeness_alignment() -> None:
    briefs = load_briefs(DEFAULT_BRIEFS_PATH)
    assert len(briefs) == 20
    complete_rows = [b for b in briefs if b["complete"] is True]
    incomplete_rows = [b for b in briefs if b["complete"] is False]
    assert len(complete_rows) == 15
    assert len(incomplete_rows) == 5

    # 3 complete briefs per industry across all 5 industries (including healthcare and banking_payments)
    ind_counts = Counter(b["industry"] for b in complete_rows)
    assert ind_counts == {
        "ecommerce": 3,
        "healthcare": 3,
        "banking_payments": 3,
        "education": 3,
        "saas_startup": 3,
    }

    for b in briefs:
        assert "synthetic, not validated against real companies" in b["dataset_label"]
        rep = assess_brief_completeness(b["text"])
        assert rep.is_complete == b["complete"]
        assert set(rep.missing_items) == set(b["expected_missing_checklist_items"])
        if not b["complete"]:
            assert len(b["expected_missing_checklist_items"]) >= 1


def test_golden_cases_reach_perfect_validator_precision_and_recall() -> None:
    cases = load_golden_cases(GOLDEN_CASES_PATH)
    categories = {c["category"] for c in cases}
    expected_defect_categories = {
        "orphan_requirement",
        "ownerless_application",
        "data_entity_zero_owners",
        "data_entity_two_owners",
        "dangling_integration_endpoint",
        "unprotected_restricted_entity",
        "unhosted_application",
        "malformed_mermaid",
        "duplicate_ids",
        "dangling_reference",
        "unconfirmed_assumption",
        "known_good",
    }
    assert expected_defect_categories.issubset(categories)
    assert sum(1 for c in cases if c["category"] == "known_good") >= 3
    assert all("synthetic, not validated against real companies" in c["dataset_label"] for c in cases)

    summary = run_golden_checks(mode="demo", golden_path=GOLDEN_CASES_PATH)
    assert summary["mode"] == "MOCK"
    assert summary["validator_precision"] == 1.0
    assert summary["validator_recall"] == 1.0
    assert summary["exact_case_matches"] == summary["n"]


def test_eval_metrics_match_hand_computed_values() -> None:
    p, r = compute_clarifying_question_pr(["company_size", "priorities", "wrong_item"], ["company_size", "budget_or_constraints"])
    assert p == round(1 / 3, 4)
    assert r == 0.5
    p_empty, r_empty = compute_clarifying_question_pr([], [])
    assert (p_empty, r_empty) == (1.0, 1.0)

    # 4 elements, 2 with needs_verification=True -> rate 0.5
    model = ArchitectureModel(
        company_name="MetricCo",
        industry="ecommerce",
        requirements=[Requirement(id="REQ-1", text="Core", req_type="functional", source="user", needs_verification=False)],
        assumptions=[Assumption(id="ASM-1", text="Peak 2x", confirmed_by_user=True, needs_verification=False)],
        departments=[DepartmentResponsibility(name="Ops", responsibilities="Run ops")],
        capabilities=[Capability(id="CAP-1", name="Cap", owning_department="Ops", requirement_ids=["REQ-1"])],
        applications=[Application(id="APP-1", name="App", purpose="Serve", owning_department="Ops", capability_ids=["CAP-1"], vendor="VendorX", needs_verification=True)],
        data_entities=[DataEntity(id="DATA-1", name="D", attributes=["id"], owning_application_id="APP-1", sensitivity_level="restricted")],
        infrastructure_components=[InfrastructureComponent(id="INFRA-1", name="Inf", component_type="compute_cluster", hosted_application_ids=["APP-1"])],
        security_controls=[SecurityControl(id="SEC-1", name="Encryption at rest & transit", protects_asset_ids=["DATA-1"], threat_addressed="Leak", needs_verification=False)],
    )
    # Elements counted by all_elements(): REQ-1 (F), ASM-1 (F), CAP-1 (F), APP-1 (T), DATA-1 (F), INFRA-1 (F), SEC-1 (F) => 1 / 7
    assert compute_needs_verification_rate(model) == round(1 / 7, 4)

    settings = StudioSettings(demo_mode=True, gemini_api_key="")
    state = {
        "architecture_model": model.model_dump(),
        "validation_report": {
            "stage": "full",
            "passed": True,
            "issues": [],
            "requirement_coverage": 1.0,
            "mermaid_validity_rate": 0.75,
        },
        "review_result": {"overall_score": 8.6},
        "orchestrator_plan": {"is_complete": False},
        "repair_summary": {"rounds_used": 2, "issues_initial": 3, "issues_fixed": 3},
        "clarifying_questions": [
            {"checklist_item": "company_size"},
            {"checklist_item": "budget_or_constraints"},
        ],
        "agent_telemetry": [
            {"agent": "orchestrator", "model": "gemini-3.5-flash-lite", "tokens": 500, "estimated_cost_usd": 0.001, "retries": 0},
            {"agent": "architecture_review", "model": "gemini-4-hydrogen", "tokens": 700, "estimated_cost_usd": 0.005, "retries": 1},
        ],
    }
    brief_rec = {
        "id": "b1",
        "industry": "ecommerce",
        "profile_id": "apex_ecommerce",
        "complete": False,
        "expected_missing_checklist_items": ["company_size", "priorities"],
    }
    row = compute_run_metrics(
        final_state=state,
        brief_record=brief_rec,
        config_name="full_pipeline",
        mode_label="LIVE",
        settings=settings,
        elapsed_s=2.5,
        generator_model="gemini-3.5-flash-lite",
        reviewer_model="gemini-4-hydrogen",
        embed_model="gemini-embedding-001",
        sdk_version="1.0.0",
        run_date_utc="2026-12-09",
        pipeline_mode="full",
    )
    assert row["requirement_coverage"] == 1.0
    assert row["validator_issues_before"] == 3
    assert row["validator_issues_after"] == 0
    assert row["repair_rounds"] == 2
    assert row["issues_fixed"] == 3
    assert row["diagram_structural_validity_rate"] == 0.75
    assert row["clarifying_question_precision"] == 0.5
    assert row["clarifying_question_recall"] == 0.5
    assert row["completeness_decision_correct"] is True
    assert row["review_score"] == 8.6
    assert row["review_score_label"] == "model judgment"
    assert row["reviewer_calls"] == 2
    assert row["hydrogen_calls"] == 2
    assert row["flash_lite_calls"] == 1
    assert row["tokens"] == 1200
    assert row["cost_usd"] == 0.006

    # When `completeness_report.is_complete` is present, it takes precedence over `orchestrator_plan`
    state_cr = {**state, "completeness_report": {"is_complete": True}, "orchestrator_plan": {"llm_claimed_complete": False}}
    row_cr = compute_run_metrics(
        final_state=state_cr,
        brief_record={**brief_rec, "complete": True},
        config_name="single_pass",
        mode_label="LIVE",
        settings=settings,
        elapsed_s=1.0,
        generator_model="gemini-3.5-flash-lite",
        reviewer_model="gemini-4-hydrogen",
        embed_model="gemini-embedding-001",
        sdk_version="1.0.0",
        run_date_utc="2026-12-09",
        pipeline_mode="full",
    )
    assert row_cr["completeness_decision_correct"] is True


def test_demo_mode_labels_mock_and_refuses_main_table_and_generates_blind_sheet(tmp_path: Path) -> None:
    with pytest.raises(PermissionError, match="MOCK only"):
        run_eval_suite(mode="demo", briefs_path=DEFAULT_BRIEFS_PATH, results_dir=tmp_path / "r", limit=1, write_main_table=True)

    res_dir = tmp_path / "results"
    sheet_path = tmp_path / "rating_sheet.md"
    key_path = tmp_path / "rating_key.json"
    csv_path, md_path, rows = run_eval_suite(
        mode="demo",
        briefs_path=DEFAULT_BRIEFS_PATH,
        results_dir=res_dir,
        limit=2,
        write_blind_sheet=True,
        blind_sheet_path=sheet_path,
        blind_key_path=key_path,
        checkpoint_path=tmp_path / "cp.json",
    )
    assert csv_path.name.startswith("MOCK_")
    assert md_path.name.startswith("MOCK_")
    assert len(rows) == 4  # 2 briefs x (single_pass + full_pipeline)
    assert all(r["mode"] == "MOCK" for r in rows)
    assert not (res_dir / "live_results.csv").exists()

    sheet_text = sheet_path.read_text(encoding="utf-8")
    sheet_lower = sheet_text.lower()
    for forbidden in (
        "validator",
        "score",
        "single_pass",
        "full_pipeline",
        "repair_history",
        "gemini-3.5-flash-lite",
        "gemini-4-hydrogen",
        "gemini-embedding-001",
    ):
        assert forbidden not in sheet_lower, f"Forbidden leak term '{forbidden}' found in blind rating sheet"
    assert "MOCK" not in sheet_text
    assert "Sample A" in sheet_text and "Sample D" in sheet_text
    assert "### Executive Overview" in sheet_text
    assert "### Traceability Matrix" in sheet_text
    assert "```mermaid" in sheet_text

    key_data = json.loads(key_path.read_text(encoding="utf-8"))
    assert len(key_data) == 4
    assert {k["config"] for k in key_data} == {"single_pass", "full_pipeline"}


def test_scripted_incomplete_brief_flow_and_schema_truncation_capture_and_18_hydrogen_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import evals.run_evals as eval_mod

    # 1. Scripted incomplete-brief flow alongside 2 complete briefs -> 5 runs total (2*2 + 1)
    res_dir = tmp_path / "scripted_res"
    sheet_path = tmp_path / "scripted_sheet.md"
    key_path = tmp_path / "scripted_key.json"
    _csv, _md, rows = run_eval_suite(
        mode="demo",
        briefs_path=DEFAULT_BRIEFS_PATH,
        results_dir=res_dir,
        brief_ids=["hc_01_complete", "ss_01_complete", "inc_04_education"],
        write_blind_sheet=True,
        blind_sheet_path=sheet_path,
        blind_key_path=key_path,
        checkpoint_path=tmp_path / "scripted_cp.json",
    )
    assert len(rows) == 5
    inc_rows = [r for r in rows if r["brief_id"] == "inc_04_education"]
    assert len(inc_rows) == 1
    assert inc_rows[0]["config"] == "full_pipeline"
    assert inc_rows[0]["questions_asked_count"] == 5
    assert inc_rows[0]["scripted_answers_applied"] == 5

    # 2. Schema-validation & truncation error capture per agent
    bad_state = {
        "architecture_model": ArchitectureModel(company_name="ErrCo", industry="ecommerce").model_dump(),
        "validation_report": {
            "stage": "full",
            "passed": False,
            "issues": [
                {
                    "validator_name": "layer_json_generation",
                    "severity": "error",
                    "message": "software_arch failed to produce valid non-truncated JSON after retry: EOF",
                    "element_ids": ["software_arch"],
                    "responsible_layer": "software_arch",
                }
            ],
            "requirement_coverage": 0.0,
            "mermaid_validity_rate": 1.0,
        },
        "agent_telemetry": [
            {"agent": "data_arch", "model": "gemini-3.5-flash-lite", "tokens": 900, "retries": 1, "estimated_cost_usd": 0.001}
        ],
        "agent_logs": ["Data Architecture: schema validation repair retry succeeded."],
    }
    events = extract_schema_truncation_events(bad_state)
    agents_flagged = {e["agent"] for e in events}
    assert "software_arch" in agents_flagged
    assert "data_arch" in agents_flagged

    # 3. Default 18-call daily Hydrogen cap in run_eval_suite
    import inspect

    sig = inspect.signature(eval_mod.run_eval_suite)
    assert sig.parameters["max_hydrogen_rpd"].default == 18

    # Simulate already having used 18 Hydrogen calls today -> hard stop before any new Hydrogen call
    cp_18 = tmp_path / "cap18.json"
    from datetime import datetime, timezone

    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    cp_18.write_text(
        json.dumps(
            {
                "daily_date_utc": today_str,
                "daily_counts": {"flash_lite": 10, "hydrogen": 18},
                "rows": [rows[0]],
                "blind_artifacts": [],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")
    with pytest.raises(RuntimeError, match="Hydrogen daily cap reached \\(18/18\\)"):
        run_eval_suite(
            mode="live",
            briefs_path=DEFAULT_BRIEFS_PATH,
            results_dir=tmp_path / "cap18_out",
            brief_ids=["hc_01_complete"],
            configs_to_run=["full_pipeline"],
            pace_seconds=0.0,
            resume=True,
            checkpoint_path=cp_18,
        )


def test_human_ratings_csv_template_and_calibration_math_and_below_10_refusal(tmp_path: Path) -> None:
    # 1. Verify blank 10-row template in repo
    with HUMAN_RATINGS_PATH.open("r", encoding="utf-8") as fh:
        template_rows = list(csv.DictReader(fh))
    assert len(template_rows) == 10
    for tr in template_rows:
        for col in ("coherence", "tradeoff_rigor", "security_depth", "clarity", "assumption_completeness"):
            assert tr[col] == ""

    # 2. Below 10 ratings refuses correlation
    cal_empty = calibrate_against_human_ratings(human_ratings_path=HUMAN_RATINGS_PATH, results_dir=tmp_path)
    assert cal_empty["enough_ratings"] is False
    assert cal_empty["message"] == "not enough human ratings"

    # 3. Hand-computed correlation, MAE (0..1 rescaled), bias, pass/fail agreement, kappa
    # 1..5 -> 0..1: (1->0.0, 3->0.5, 5->1.0); 1..10 -> 0..1: (1->0.0, 5.5->0.5, 10->1.0)
    assert rescale_human_1_to_5(1.0) == 0.0
    assert rescale_human_1_to_5(5.0) == 1.0
    assert rescale_judge_1_to_10(1.0) == 0.0
    assert rescale_judge_1_to_10(10.0) == 1.0
    assert pearson_r([0.0, 0.5, 1.0], [0.0, 0.5, 1.0]) == 1.0
    assert spearman_rho([10, 20, 30], [1, 2, 3]) == 1.0
    assert mean_absolute_error([0.5, 1.0], [0.25, 0.5]) == 0.375
    assert mean_bias([0.5, 1.0], [0.25, 0.5]) == 0.375
    assert pass_fail_agreement([True, True, False, False], [True, False, False, True]) == 0.5
    assert cohens_kappa([True, False, True, False], [True, False, True, False]) == 1.0

    # End-to-end join across 10 synthetic completed rows (in tmp_path)
    eval_csv = tmp_path / "LIVE_test.csv"
    with eval_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["brief_id", "config", "review_score"])
        w.writeheader()
        for i in range(10):
            w.writerow({"brief_id": f"b_{i}", "config": "full_pipeline", "review_score": str(1.0 + i)})  # 1..10

    ratings_csv = tmp_path / "ratings.csv"
    with ratings_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(
            fh,
            fieldnames=["brief_id", "config", "coherence", "tradeoff_rigor", "security_depth", "clarity", "assumption_completeness", "approve_yes_no"],
        )
        w.writeheader()
        for i in range(10):
            score_1_5 = 1.0 + (4.0 * i / 9.0)  # exact linear match to 1..10 -> 0..1!
            approve = "yes" if score_1_5 >= 4.0 else "no"
            w.writerow({
                "brief_id": f"b_{i}",
                "config": "full_pipeline",
                "coherence": f"{score_1_5:.6f}",
                "tradeoff_rigor": f"{score_1_5:.6f}",
                "security_depth": f"{score_1_5:.6f}",
                "clarity": f"{score_1_5:.6f}",
                "assumption_completeness": f"{score_1_5:.6f}",
                "approve_yes_no": approve,
            })

    cal = calibrate_against_human_ratings(human_ratings_path=ratings_csv, results_dir=tmp_path, eval_csv=eval_csv)
    assert cal["enough_ratings"] is True
    assert cal["n"] == 10
    assert cal["pearson_r"] == 1.0
    assert cal["spearman_rho"] == 1.0
    assert cal["mae"] == 0.0
    assert cal["mean_bias"] == 0.0
    # Wait: verify report includes n and < 30 disclaimer
    md_rep = format_calibration_markdown(
        {
            "mode": "MOCK",
            "n": 14,
            "tp": 12,
            "fp": 0,
            "fn": 0,
            "validator_precision": 1.0,
            "validator_recall": 1.0,
            "exact_case_matches": 14,
            "exact_case_accuracy": 1.0,
            "rows": [],
        },
        cal,
        timestamp="20261209_000000",
    )
    assert "fewer than 30 samples" in md_rep
    assert "`n=10`" in md_rep


def test_live_safeguards_missing_key_cost_stop_rpd_cap_and_checkpoint_resume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import evals.run_evals as eval_mod

    # 1. Missing API key in live mode must refuse silent MOCK fallback
    monkeypatch.setenv("GEMINI_API_KEY", "")
    with pytest.raises(RuntimeError, match="Refusing to silently fall back to MOCK"):
        run_eval_suite(mode="live", briefs_path=DEFAULT_BRIEFS_PATH, results_dir=tmp_path / "nokey", limit=1)

    # Set fake API key in env and mock workflow functions to simulate offline live calls
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-key-never-called")
    call_log: list[tuple[str, str]] = []

    fake_model = ArchitectureModel(
        company_name="FakeLiveCo",
        industry="ecommerce",
        requirements=[Requirement(id="REQ-1", text="Core", req_type="functional", source="user")],
        assumptions=[Assumption(id="ASM-1", text="Scale 2x", confirmed_by_user=True)],
        departments=[DepartmentResponsibility(name="Ops", responsibilities="Ops")],
        capabilities=[Capability(id="CAP-1", name="Core", owning_department="Ops", requirement_ids=["REQ-1"])],
        applications=[Application(id="APP-1", name="App", purpose="App", owning_department="Ops", capability_ids=["CAP-1"])],
        data_entities=[DataEntity(id="DATA-1", name="Data", attributes=["id"], owning_application_id="APP-1", sensitivity_level="internal")],
        infrastructure_components=[InfrastructureComponent(id="INFRA-1", name="Inf", component_type="compute_cluster", hosted_application_ids=["APP-1"])],
        security_controls=[SecurityControl(id="SEC-1", name="Enc", protects_asset_ids=["DATA-1"], threat_addressed="Leak")],
    )

    def fake_orch(*, brief, industry_id, profile_id, settings, pipeline_mode, require_human_checkpoints):
        return {
            "brief": brief,
            "industry_id": industry_id,
            "profile_id": profile_id,
            "architecture_model": fake_model.model_dump(),
            "orchestrator_plan": {"is_complete": True},
            "clarifying_questions": [],
            "agent_telemetry": [{"agent": "orchestrator", "model": "gemini-3.5-flash-lite", "tokens": 1000, "estimated_cost_usd": 0.25, "mode": "gemini", "retries": 0}],
        }

    def fake_layers(state, *, settings, pipeline_mode, enable_repair_loop):
        cfg_tag = "full_pipeline" if enable_repair_loop else "single_pass"
        call_log.append((state["brief"][:20], cfg_tag))
        st = dict(state)
        st["validation_report"] = {"stage": "full", "passed": True, "issues": [], "requirement_coverage": 1.0, "mermaid_validity_rate": 1.0}
        st["repair_summary"] = {"rounds_used": 1 if enable_repair_loop else 0, "issues_initial": 0, "issues_fixed": 0}
        return st

    def fake_review(state, *, settings):
        st = dict(state)
        tel = list(st.get("agent_telemetry") or [])
        tel.append({"agent": "architecture_review", "model": "gemini-4-hydrogen", "tokens": 1000, "estimated_cost_usd": 0.40, "mode": "gemini", "retries": 0})
        st["agent_telemetry"] = tel
        st["review_result"] = {"overall_score": 9.0, "gate_passed": True}
        return st

    monkeypatch.setattr(eval_mod, "run_ea_orchestration", fake_orch)
    monkeypatch.setattr(eval_mod, "run_ea_layers", fake_layers)
    monkeypatch.setattr(eval_mod, "run_ea_review_loop", fake_review)

    # 2. Cost cap stop ($0.60): single_pass ($0.25) completes & checkpoints, full_pipeline ($0.25+$0.40 = $0.90 total) triggers cost stop AFTER saving
    cp_file = tmp_path / "live_cp.json"
    with pytest.raises(RuntimeError, match="exceeded cap"):
        run_eval_suite(
            mode="live",
            briefs_path=DEFAULT_BRIEFS_PATH,
            results_dir=tmp_path / "live_cost",
            limit=1,
            pace_seconds=0.0,
            max_cost_usd=0.60,
            checkpoint_path=cp_file,
        )
    saved_cp = json.loads(cp_file.read_text(encoding="utf-8"))
    assert len(saved_cp["rows"]) == 2  # both single_pass and full_pipeline for brief 1 recorded in checkpoint before raise!

    # 3. Daily Hydrogen RPD cap stop + --resume skips completed runs
    cp_rpd = tmp_path / "rpd_cp.json"
    with pytest.raises(RuntimeError, match="Hydrogen daily cap"):
        run_eval_suite(
            mode="live",
            briefs_path=DEFAULT_BRIEFS_PATH,
            results_dir=tmp_path / "live_rpd",
            limit=2,
            pace_seconds=0.0,
            max_cost_usd=10.0,
            max_hydrogen_rpd=2,
            checkpoint_path=cp_rpd,
        )
    cp_state = json.loads(cp_rpd.read_text(encoding="utf-8"))
    # Brief 1 (single_pass + full_pipeline = 1 hydrogen call used), Brief 2 single_pass (0 hydrogen needed), stopped before Brief 2 full_pipeline (needs 2 > remaining 1)!
    assert cp_state["daily_counts"]["hydrogen"] == 1
    calls_before_resume = len(call_log)
    # Resume on same day with higher quota -> only Brief 2 full_pipeline runs (completed runs skipped!)
    _csv, _md, resumed_rows = run_eval_suite(
        mode="live",
        briefs_path=DEFAULT_BRIEFS_PATH,
        results_dir=tmp_path / "live_rpd",
        limit=2,
        pace_seconds=0.0,
        max_cost_usd=10.0,
        max_hydrogen_rpd=20,
        resume=True,
        checkpoint_path=cp_rpd,
    )
    assert len(resumed_rows) == 4
    assert len(call_log) == calls_before_resume + 1


def test_live_plan_estimator_computes_20_brief_schedule() -> None:
    cfg = StudioSettings(
        demo_mode=False,
        gemini_api_key="dummy",
        gemini_model="gemini-3.5-flash-lite",
        reviewer_model="gemini-4-hydrogen",
    )
    plan = estimate_ea_live_plan(20, cfg, max_flash_lite_rpd=500, max_hydrogen_rpd=20)
    assert plan["briefs"] == 20
    assert plan["hydrogen_schedule"]["days_needed_worst_case"] >= 3
    assert plan["worst_case"]["output_plus_thinking_tokens"] > 0
    assert plan["expected"]["hydrogen_calls"] == 40
    assert plan["worst_case"]["hydrogen_calls"] == 60
