"""EA evaluation harness comparing (a) single_pass vs. (b) full_pipeline with live quota safeguards."""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from evals.calibrate_judge import generate_blind_rating_sheet  # noqa: E402
from studio.config import StudioSettings  # noqa: E402
from studio.ea.schemas import ArchReviewReport, ArchitectureModel, ValidationReport  # noqa: E402
from studio.ea.templates import COMPANY_PROFILES  # noqa: E402
from studio.ea.validators import compute_security_checklist_coverage  # noqa: E402
from studio.graph.workflow import (  # noqa: E402
    resume_ea_after_assumptions,
    run_ea_layers,
    run_ea_orchestration,
    run_ea_review_loop,
)

DEFAULT_BRIEFS_PATH = ROOT_DIR / "evals" / "briefs.jsonl"
RESULTS_DIR = ROOT_DIR / "evals" / "results"
MAIN_LIVE_RESULTS_CSV = RESULTS_DIR / "live_results.csv"
MAIN_LIVE_SUMMARY_MD = RESULTS_DIR / "live_summary.md"
BLIND_SHEET_PATH = ROOT_DIR / "evals" / "rating_sheet.md"
BLIND_KEY_PATH = ROOT_DIR / "evals" / "rating_key.json"

FREE_TIER_LIMITS: dict[str, dict[str, Any]] = {
    "gemini-3.5-flash-lite": {"rpm": 15, "rpd": 500, "recommended_pace_s": 6.5},
    "gemini-4-hydrogen": {"rpm": 5, "rpd": 20, "recommended_pace_s": 13.0},
}

DEFAULT_SCRIPTED_CHECKLIST_ANSWERS: dict[str, str] = {
    "industry": "Digital platform operating multi-team core services.",
    "company_size": "Approximately 120 staff across 2 operating hubs.",
    "departments_or_operations": "Core operations cover admissions, live online classes, quiz assessments, scheduling, and finance support.",
    "existing_systems": "Currently using Moodle LMS and manual Google Sheets trackers.",
    "compliance_or_regulatory": "Must enforce student privacy and minor-data protection audit logging.",
    "budget_or_constraints": "Constrained budget capped at $5,000/month with a 5-month delivery timeline.",
    "scale_and_growth": "Handling 8,000 concurrent students with 2x growth expected over 12 months.",
    "priorities": "Top priorities are uninterrupted weekend exam reliability and low quiz latency.",
}

CSV_FIELDS = [
    "brief_id",
    "industry",
    "profile_id",
    "complete_brief",
    "config",
    "mode",
    "generator_model",
    "reviewer_model",
    "embed_model",
    "sdk_version",
    "run_date_utc",
    "pipeline_mode",
    "max_output_tokens",
    "thinking_level",
    "requirement_coverage",
    "validator_issues_before",
    "validator_issues_after",
    "repair_rounds",
    "issues_fixed",
    "diagram_structural_validity_rate",
    "security_checklist_coverage",
    "needs_verification_count",
    "needs_verification_rate",
    "questions_asked_count",
    "scripted_answers_applied",
    "clarifying_question_precision",
    "clarifying_question_recall",
    "completeness_decision_correct",
    "review_score",
    "review_score_label",
    "review_rounds_used",
    "reviewer_calls",
    "flash_lite_calls",
    "hydrogen_calls",
    "search_enabled",
    "grounding_dropped",
    "schema_truncation_errors",
    "tokens",
    "cost_usd",
    "latency_s",
]


def _get_genai_sdk_version() -> str:
    try:
        from google import genai  # type: ignore

        return str(getattr(genai, "__version__", "unknown"))
    except ImportError:
        return "not_installed"


def load_briefs(
    briefs_path: Path = DEFAULT_BRIEFS_PATH,
    limit: int | None = None,
    brief_ids: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Load synthetic EA evaluation briefs from JSONL, optionally filtered or truncated."""
    lines = [ln.strip() for ln in briefs_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    briefs = [json.loads(ln) for ln in lines]
    if brief_ids:
        wanted = set(brief_ids)
        briefs = [b for b in briefs if b.get("id") in wanted]
    if limit is not None and limit > 0:
        return briefs[:limit]
    return briefs


def compute_clarifying_question_pr(
    predicted_items: list[str],
    expected_missing_items: list[str],
) -> tuple[float, float]:
    """Compute precision and recall of clarifying questions against expected missing checklist items."""
    pred = {str(x).strip() for x in predicted_items if str(x).strip()}
    exp = {str(x).strip() for x in expected_missing_items if str(x).strip()}
    if not exp and not pred:
        return 1.0, 1.0
    if not exp and pred:
        return 0.0, 1.0
    if exp and not pred:
        return 0.0, 0.0
    tp = len(pred & exp)
    precision = round(tp / len(pred), 4)
    recall = round(tp / len(exp), 4)
    return precision, recall


def compute_needs_verification_rate(model: ArchitectureModel) -> float:
    """Compute fraction of typed model elements flagged with `needs_verification=True`."""
    elements = model.all_elements()
    if not elements:
        return 0.0
    flagged = sum(1 for _layer, elem in elements if bool(elem.needs_verification))
    return round(flagged / len(elements), 4)


def build_scripted_answers_for_questions(
    questions: list[dict[str, Any]],
    scripted_answers: dict[str, str] | None = None,
) -> dict[str, str]:
    """Build deterministic answers keyed by `question_id` for Checkpoint 1 incomplete-brief runs."""
    mapping = {**DEFAULT_SCRIPTED_CHECKLIST_ANSWERS, **(scripted_answers or {})}
    replies: dict[str, str] = {}
    for q in questions:
        qid = str(q.get("question_id", "") or "").strip()
        item_key = str(q.get("checklist_item", "") or "").strip()
        ans = mapping.get(qid) or mapping.get(item_key)
        if not ans and item_key:
            ans = f"Confirmed scripted detail for {item_key}."
        if qid and ans:
            replies[qid] = ans
        elif item_key and ans:
            replies[item_key] = ans
    return replies


def extract_schema_truncation_events(final_state: dict[str, Any]) -> list[dict[str, str]]:
    """Collect per-agent JSON schema-validation or truncation errors/retries from final state."""
    events: list[dict[str, str]] = []
    all_issues = list(final_state.get("pending_diagram_issues") or [])
    val_rep = final_state.get("validation_report") or {}
    if isinstance(val_rep, dict):
        all_issues.extend(list(val_rep.get("issues") or []))

    seen_keys: set[tuple[str, str, str]] = set()
    for iss in all_issues:
        vname = str(iss.get("validator_name", ""))
        msg = str(iss.get("message", ""))
        layer = str(iss.get("responsible_layer", "unknown"))
        lower_m = msg.lower()
        if vname == "layer_json_generation" or any(
            kw in lower_m for kw in ("truncat", "invalid json", "non-truncated json", "schema")
        ):
            key = (layer, vname or "schema_error", msg[:120])
            if key not in seen_keys:
                seen_keys.add(key)
                events.append({"agent": layer, "type": vname or "schema_error", "detail": msg})

    for t in list(final_state.get("agent_telemetry") or []):
        retries = int(t.get("retries", 0) or 0)
        if retries > 0:
            agent = str(t.get("agent", "unknown"))
            detail = f"retries={retries}, model={t.get('model', '')}"
            key = (agent, "llm_retry_or_schema_repair", detail)
            if key not in seen_keys:
                seen_keys.add(key)
                events.append({"agent": agent, "type": "llm_retry_or_schema_repair", "detail": detail})

    for log_line in list(final_state.get("agent_logs") or []):
        low = str(log_line).lower()
        if any(kw in low for kw in ("truncat", "invalid json", "failed to produce valid", "schema validation")):
            prefix = str(log_line).split(":", 1)[0].strip() or "unknown"
            key = (prefix, "agent_log_warning", str(log_line)[:120])
            if key not in seen_keys:
                seen_keys.add(key)
                events.append({"agent": prefix, "type": "agent_log_warning", "detail": str(log_line)})

    return events


def compute_run_metrics(
    *,
    final_state: dict[str, Any],
    brief_record: dict[str, Any],
    config_name: str,
    mode_label: str,
    settings: StudioSettings,
    elapsed_s: float,
    generator_model: str,
    reviewer_model: str,
    embed_model: str,
    sdk_version: str,
    run_date_utc: str,
    pipeline_mode: str,
) -> dict[str, Any]:
    """Deterministically compute all EA evaluation metrics from final state in code."""
    model = ArchitectureModel.model_validate(final_state.get("architecture_model") or {})
    val_report = ValidationReport.model_validate(final_state.get("validation_report") or {})
    rev_report = ArchReviewReport.model_validate(final_state.get("review_result") or {})
    orch_plan = final_state.get("orchestrator_plan") or {}
    repair_summary = final_state.get("repair_summary") or {}
    clarifying_qs = list(final_state.get("clarifying_questions") or [])
    telemetry = list(final_state.get("agent_telemetry") or [])

    if config_name == "single_pass":
        issues_before = len([i for i in val_report.issues if i.severity == "error"])
        issues_after = issues_before
        repair_rounds = 0
        issues_fixed = 0
        review_score = 0.0
        review_label = "not_run"
        review_rounds_used = 0
        reviewer_calls = 0
    else:
        issues_after = len([i for i in val_report.issues if i.severity == "error"])
        issues_before = int(repair_summary.get("issues_initial", issues_after))
        repair_rounds = int(repair_summary.get("rounds_used", len(final_state.get("repair_history") or [])))
        issues_fixed = int(repair_summary.get("issues_fixed", max(0, issues_before - issues_after)))
        review_score = float(rev_report.overall_score or 0.0)
        review_label = "model judgment"
        review_rounds_used = len(final_state.get("review_history") or [])
        reviewer_calls = sum(
            1 + int(t.get("retries", 0))
            for t in telemetry
            if str(t.get("agent", "")) == "architecture_review"
        )

    sec_cov, _missing_sec, _notice = compute_security_checklist_coverage(model, industry=model.industry)
    predicted_missing = [str(q.get("checklist_item", "")).strip() for q in clarifying_qs if q.get("checklist_item")]
    expected_missing = list(brief_record.get("expected_missing_checklist_items") or [])
    cq_prec, cq_rec = compute_clarifying_question_pr(predicted_missing, expected_missing)
    comp_rep = final_state.get("completeness_report") or {}
    comp_val = comp_rep["is_complete"] if "is_complete" in comp_rep else orch_plan.get("is_complete", False)
    comp_correct = bool(comp_val) == bool(brief_record.get("complete", False))
    schema_events = extract_schema_truncation_events(final_state)

    rev_models = {m for m in (settings.reviewer_model, settings.gemini_pro_model) if m}
    hydrogen_calls = sum(
        1 + int(t.get("retries", 0))
        for t in telemetry
        if str(t.get("model", "")) in rev_models or str(t.get("agent", "")) == "architecture_review"
    )
    flash_lite_calls = sum(
        1 + int(t.get("retries", 0))
        for t in telemetry
        if str(t.get("model", "")) not in rev_models
        and str(t.get("agent", "")) != "architecture_review"
        and str(t.get("model", "")) != "deterministic"
    )
    total_tokens = sum(int(t.get("tokens", 0)) for t in telemetry) or int(final_state.get("tokens_used", 0))
    total_cost = round(sum(float(t.get("estimated_cost_usd", 0.0)) for t in telemetry), 6)

    return {
        "brief_id": brief_record["id"],
        "industry": brief_record["industry"],
        "profile_id": brief_record.get("profile_id") or "",
        "complete_brief": bool(brief_record.get("complete", False)),
        "config": config_name,
        "mode": mode_label,
        "generator_model": generator_model,
        "reviewer_model": reviewer_model,
        "embed_model": embed_model,
        "sdk_version": sdk_version,
        "run_date_utc": run_date_utc,
        "pipeline_mode": pipeline_mode,
        "max_output_tokens": settings.max_output_tokens,
        "thinking_level": settings.thinking_level,
        "requirement_coverage": round(float(val_report.requirement_coverage), 4),
        "validator_issues_before": issues_before,
        "validator_issues_after": issues_after,
        "repair_rounds": repair_rounds,
        "issues_fixed": issues_fixed,
        "diagram_structural_validity_rate": round(float(val_report.mermaid_validity_rate), 4),
        "security_checklist_coverage": round(float(sec_cov), 4),
        "needs_verification_count": int(model.needs_verification_count),
        "needs_verification_rate": compute_needs_verification_rate(model),
        "questions_asked_count": len(clarifying_qs),
        "scripted_answers_applied": len(final_state.get("user_answers") or {}),
        "clarifying_question_precision": cq_prec,
        "clarifying_question_recall": cq_rec,
        "completeness_decision_correct": comp_correct,
        "review_score": round(review_score, 4),
        "review_score_label": review_label,
        "review_rounds_used": review_rounds_used,
        "reviewer_calls": reviewer_calls,
        "flash_lite_calls": flash_lite_calls,
        "hydrogen_calls": hydrogen_calls,
        "search_enabled": bool(settings.enable_web_search),
        "grounding_dropped": bool(final_state.get("grounding_dropped", False)),
        "schema_truncation_errors": json.dumps(schema_events) if schema_events else "[]",
        "tokens": int(total_tokens),
        "cost_usd": total_cost,
        "latency_s": round(elapsed_s, 4),
    }


def estimate_ea_live_plan(
    num_briefs: int,
    settings: StudioSettings,
    *,
    max_flash_lite_rpd: int = 500,
    max_hydrogen_rpd: int = 20,
    max_cost_usd: float = 0.60,
) -> dict[str, Any]:
    """Compute expected + worst-case calls, tokens (with thinking), cost, and multi-day batch plan."""
    gen_model = settings.gemini_model
    rev_model = settings.reviewer_model or settings.gemini_model
    is_mvp = str(settings.pipeline_mode).lower() == "mvp"
    layer_count = 4 if is_mvp else 6  # business_arch, business_process, software, data, [+ cloud, security]

    # Single pass: orchestrator (1) + layers (6 or 4), 0 reviewer calls
    sp_exp_flash = 1 + layer_count
    sp_wc_flash = sp_exp_flash * 2  # up to 1 JSON validation retry or chunk per call
    sp_exp_h = 0
    sp_wc_h = 0

    # Full pipeline: orchestrator + layers + up to max_validation_rounds repairs + architecture review loop
    # Note: max_review_rounds=1 -> 1 initial review + at most 1 repair pass + 1 re-review = 2 Hydrogen calls nominal
    # Hard guardrail MAX_REVIEWER_CALLS_PER_RUN caps Hydrogen at max_reviewer_calls_per_run (default 3)
    max_rev_calls = max(1, int(settings.max_reviewer_calls_per_run))
    fp_exp_flash = 1 + layer_count + 1  # avg ~1 validation patch call
    fp_wc_flash = sp_wc_flash + min(layer_count, int(settings.max_validation_rounds) * 3) + 2  # repair + review patch retries
    fp_exp_h = min(2, max_rev_calls)  # initial review + 1 re-review
    fp_wc_h = max_rev_calls

    exp_flash_total = num_briefs * (sp_exp_flash + fp_exp_flash)
    wc_flash_total = num_briefs * (sp_wc_flash + fp_wc_flash)
    exp_h_total = num_briefs * (sp_exp_h + fp_exp_h)
    wc_h_total = num_briefs * (sp_wc_h + fp_wc_h)

    # Output token caps per configured agent stage (includes thinking under unified MAX_OUTPUT_TOKENS caps)
    layer_caps = [
        settings.orchestrator_max_output_tokens,
        settings.business_arch_max_output_tokens,
        settings.business_process_max_output_tokens,
        settings.software_arch_max_output_tokens,
        settings.data_arch_max_output_tokens,
    ]
    if not is_mvp:
        layer_caps.extend([settings.cloud_infra_max_output_tokens, settings.security_arch_max_output_tokens])
    avg_flash_cap = round(sum(layer_caps) / len(layer_caps))
    rev_cap = int(settings.arch_review_max_output_tokens)
    wc_out_cap = max(int(settings.max_output_tokens), avg_flash_cap)

    exp_in_tok = 1600
    exp_out_tok = 650
    wc_in_tok = 2400

    exp_cost = settings.estimate_cost_usd(
        gen_model,
        exp_flash_total * (exp_in_tok + exp_out_tok),
        input_tokens=exp_flash_total * exp_in_tok,
        output_tokens=exp_flash_total * exp_out_tok,
    ) + settings.estimate_cost_usd(
        rev_model,
        exp_h_total * (exp_in_tok + exp_out_tok),
        input_tokens=exp_h_total * exp_in_tok,
        output_tokens=exp_h_total * exp_out_tok,
    )

    wc_flash_out = wc_flash_total * wc_out_cap  # includes thinking tokens up to per-call cap
    wc_h_out = wc_h_total * max(rev_cap, int(settings.max_output_tokens))
    wc_cost = settings.estimate_cost_usd(
        gen_model,
        wc_flash_total * wc_in_tok + wc_flash_out,
        input_tokens=wc_flash_total * wc_in_tok,
        output_tokens=wc_flash_out,
    ) + settings.estimate_cost_usd(
        rev_model,
        wc_h_total * wc_in_tok + wc_h_out,
        input_tokens=wc_h_total * wc_in_tok,
        output_tokens=wc_h_out,
    )

    briefs_per_day_expected = max_hydrogen_rpd // max(1, fp_exp_h)
    briefs_per_day_worst_case = max_hydrogen_rpd // max(1, fp_wc_h)
    days_expected = math.ceil(exp_h_total / max(1, max_hydrogen_rpd)) if num_briefs else 0
    days_worst_case = math.ceil(wc_h_total / max(1, max_hydrogen_rpd)) if num_briefs else 0

    batch_plan: list[dict[str, Any]] = []
    if num_briefs > 0:
        day_num = 1
        remaining = num_briefs
        idx_start = 1
        while remaining > 0:
            batch_n = min(remaining, max(1, briefs_per_day_worst_case))
            idx_end = idx_start + batch_n - 1
            entry: dict[str, Any] = {
                "day": day_num,
                "single_pass_briefs": f"1..{num_briefs}" if day_num == 1 else "already completed on Day 1",
                "full_pipeline_briefs": f"{idx_start}..{idx_end} ({batch_n} briefs)",
                "planned_hydrogen_worst_case": batch_n * fp_wc_h,
                "planned_flash_lite_worst_case": (num_briefs * sp_wc_flash if day_num == 1 else 0) + batch_n * fp_wc_flash,
            }
            batch_plan.append(entry)
            remaining -= batch_n
            idx_start = idx_end + 1
            day_num += 1

    return {
        "briefs": num_briefs,
        "total_runs": num_briefs * 2,
        "pipeline_mode": settings.pipeline_mode,
        "generator_model": gen_model,
        "reviewer_model": rev_model,
        "embed_model": settings.gemini_embed_model,
        "max_output_tokens_cap": int(settings.max_output_tokens),
        "per_agent_output_caps": {
            "orchestrator": int(settings.orchestrator_max_output_tokens),
            "business_arch": int(settings.business_arch_max_output_tokens),
            "business_process": int(settings.business_process_max_output_tokens),
            "software_arch": int(settings.software_arch_max_output_tokens),
            "data_arch": int(settings.data_arch_max_output_tokens),
            "cloud_infra": int(settings.cloud_infra_max_output_tokens),
            "security_arch": int(settings.security_arch_max_output_tokens),
            "arch_review": rev_cap,
        },
        "thinking_level": settings.thinking_level,
        "free_tier_limits": {
            "flash_lite_rpm": 15,
            "flash_lite_rpd": max_flash_lite_rpd,
            "hydrogen_rpm": 5,
            "hydrogen_rpd": max_hydrogen_rpd,
        },
        "per_brief_calls": {
            "single_pass": {"flash_lite_expected": sp_exp_flash, "flash_lite_worst_case": sp_wc_flash, "hydrogen_expected": 0, "hydrogen_worst_case": 0},
            "full_pipeline": {"flash_lite_expected": fp_exp_flash, "flash_lite_worst_case": fp_wc_flash, "hydrogen_expected": fp_exp_h, "hydrogen_worst_case": fp_wc_h},
        },
        "expected": {
            "flash_lite_calls": exp_flash_total,
            "hydrogen_calls": exp_h_total,
            "total_tokens": (exp_flash_total + exp_h_total) * (exp_in_tok + exp_out_tok),
            "estimated_cost_usd": round(exp_cost, 4),
        },
        "worst_case": {
            "flash_lite_calls": wc_flash_total,
            "hydrogen_calls": wc_h_total,
            "output_plus_thinking_tokens": wc_flash_out + wc_h_out,
            "total_tokens": (wc_flash_total + wc_h_total) * wc_in_tok + wc_flash_out + wc_h_out,
            "estimated_cost_usd": round(wc_cost, 4),
        },
        "hydrogen_schedule": {
            "briefs_per_day_expected": briefs_per_day_expected,
            "briefs_per_day_worst_case": briefs_per_day_worst_case,
            "days_needed_expected": days_expected,
            "days_needed_worst_case": days_worst_case,
            "batch_plan": batch_plan,
        },
        "max_cost_usd_guard": max_cost_usd,
    }


def _mean_std(values: list[float]) -> tuple[float, float]:
    if not values:
        return 0.0, 0.0
    if len(values) == 1:
        return round(values[0], 4), 0.0
    return round(statistics.mean(values), 4), round(statistics.stdev(values), 4)


def build_summary_markdown(
    rows: list[dict[str, Any]],
    *,
    mode_label: str,
    timestamp: str,
    metadata: dict[str, Any] | None = None,
) -> str:
    """Build EA Markdown evaluation summary comparing (a) single_pass vs (b) full_pipeline."""
    single_rows = [r for r in rows if r["config"] == "single_pass"]
    loop_rows = [r for r in rows if r["config"] == "full_pipeline"]
    meta = metadata or {}

    metrics_spec = [
        ("Requirement Coverage", "requirement_coverage", ".2%"),
        ("Validator Issues Before Repair", "validator_issues_before", ".2f"),
        ("Validator Issues After Repair", "validator_issues_after", ".2f"),
        ("Repair Rounds Used", "repair_rounds", ".2f"),
        ("Validator Issues Fixed", "issues_fixed", ".2f"),
        ("Diagram Structural Validity Rate", "diagram_structural_validity_rate", ".2%"),
        ("Security Checklist Coverage", "security_checklist_coverage", ".2%"),
        ("Needs-Verification Rate", "needs_verification_rate", ".2%"),
        ("Clarifying Question Precision", "clarifying_question_precision", ".2%"),
        ("Clarifying Question Recall", "clarifying_question_recall", ".2%"),
        ("Review Score (/10, model judgment)", "review_score", ".2f"),
        ("Reviewer Calls / Run", "reviewer_calls", ".2f"),
        ("Tokens / Run", "tokens", ".1f"),
        ("Cost / Run (USD)", "cost_usd", ".5f"),
        ("Latency (s)", "latency_s", ".3f"),
    ]

    if mode_label == "LIVE":
        banner = f"# LIVE — Enterprise Architect AI Evaluation Summary ({timestamp})\n\n"
    else:
        banner = (
            f"# MOCK — Enterprise Architect AI Offline Demo Summary ({timestamp})\n\n"
            "> **MOCK NOTICE:** Executed in `--mode demo` using offline deterministic fixtures (`MOCK`). "
            "Excluded from the main live results table.\n\n"
        )

    n_briefs = max(len(single_rows), len(loop_rows))
    lines = [
        banner,
        f"- **Briefs Evaluated:** `n={n_briefs}` (`synthetic, not validated against real companies`)",
        f"- **Mode:** `{mode_label}` | **Pipeline Mode:** `{meta.get('pipeline_mode', 'full')}`",
        f"- **Generator Model:** `{meta.get('generator_model', 'unknown')}` | **Reviewer Model:** `{meta.get('reviewer_model', 'unknown')}`",
        f"- **Embed Model:** `{meta.get('embed_model', 'unknown')}` | **google-genai SDK:** `{meta.get('sdk_version', 'unknown')}`",
        f"- **Date (UTC):** `{meta.get('run_date_utc', timestamp)}` | **Output Cap:** `{meta.get('max_output_tokens', '')}` | **Thinking:** `{meta.get('thinking_level', '')}`",
        "> **Review Score Label:** `model judgment` — deterministic validator counts and review scores are reported separately.",
        "",
        "| Metric | (a) Single Pass (Mean ± Std) | (b) Full Pipeline (Mean ± Std) | Delta (b - a) |",
        "| --- | :---: | :---: | :---: |",
    ]

    for label, key, fmt in metrics_spec:
        s_vals = [float(r[key]) for r in single_rows]
        l_vals = [float(r[key]) for r in loop_rows]
        s_m, s_sd = _mean_std(s_vals)
        l_m, l_sd = _mean_std(l_vals)
        delta = l_m - s_m
        sign = "+" if delta >= 0 else ""

        def _fmt(m: float, sd: float, present: bool) -> str:
            if not present:
                return "n/a"
            if fmt.endswith("%"):
                return f"{m:.1%} ± {sd:.1%}"
            return f"{format(m, fmt)} ± {format(sd, fmt)}"

        s_str = _fmt(s_m, s_sd, bool(single_rows))
        l_str = _fmt(l_m, l_sd, bool(loop_rows))
        if not single_rows or not loop_rows:
            d_str = "n/a"
        elif fmt.endswith("%"):
            d_str = f"{sign}{delta:.1%}"
        else:
            d_str = f"{sign}{format(delta, fmt)}"
        lines.append(f"| {label} | {s_str} | {l_str} | {d_str} |")

    return "\n".join(lines) + "\n"


def _save_checkpoint(
    cp_file: Path,
    *,
    daily_date: str,
    daily_counts: dict[str, int],
    rows: list[dict[str, Any]],
    blind_artifacts: list[dict[str, Any]],
) -> None:
    cp_file.parent.mkdir(parents=True, exist_ok=True)
    cp_file.write_text(
        json.dumps(
            {
                "daily_date_utc": daily_date,
                "daily_counts": daily_counts,
                "rows": rows,
                "blind_artifacts": blind_artifacts,
            },
            indent=2,
        ),
        encoding="utf-8",
    )


def run_eval_suite(
    *,
    mode: str = "demo",
    briefs_path: Path = DEFAULT_BRIEFS_PATH,
    results_dir: Path = RESULTS_DIR,
    limit: int | None = None,
    brief_ids: list[str] | None = None,
    write_main_table: bool = False,
    write_blind_sheet: bool = False,
    blind_sheet_path: Path = BLIND_SHEET_PATH,
    blind_key_path: Path = BLIND_KEY_PATH,
    pace_seconds: float | None = None,
    max_cost_usd: float = 0.60,
    max_flash_lite_rpd: int = 500,
    max_hydrogen_rpd: int = 18,
    pipeline_mode: str | None = None,
    configs_to_run: list[str] | None = None,
    scripted_answers: dict[str, str] | None = None,
    resume: bool = False,
    checkpoint_path: Path | None = None,
    main_csv_path: Path = MAIN_LIVE_RESULTS_CSV,
    main_md_path: Path = MAIN_LIVE_SUMMARY_MD,
) -> tuple[Path, Path, list[dict[str, Any]]]:
    """Run (a) single_pass and (b) full_pipeline across EA briefs with live quota & cost safeguards."""
    normalized_mode = mode.strip().lower()
    if normalized_mode not in {"demo", "live"}:
        raise ValueError(f"Unsupported mode '{mode}'. Use 'demo' or 'live'.")

    if normalized_mode == "demo" and write_main_table:
        raise PermissionError(
            "Refusing to write to the main live results table in --mode demo. Demo outputs are MOCK only."
        )

    base_settings = StudioSettings()
    if normalized_mode == "live" and not base_settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is required for --mode live. Refusing to silently fall back to MOCK.")

    briefs = load_briefs(briefs_path, limit=limit, brief_ids=brief_ids)
    results_dir.mkdir(parents=True, exist_ok=True)
    mode_label = "MOCK" if normalized_mode == "demo" else "LIVE"
    sdk_version = _get_genai_sdk_version()
    run_date_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    eff_pipeline_mode = (pipeline_mode or base_settings.pipeline_mode or "full").strip().lower()
    generator_model = "mock" if normalized_mode == "demo" else base_settings.gemini_model
    reviewer_model = "mock" if normalized_mode == "demo" else (base_settings.reviewer_model or base_settings.gemini_model)
    embed_model = "mock_tfidf" if normalized_mode == "demo" else base_settings.gemini_embed_model

    # Respect 6.5s min pace for Flash Lite (15 RPM); review pacing adds extra margin when needed
    effective_pace = (
        pace_seconds
        if pace_seconds is not None
        else (6.5 if normalized_mode == "live" else 0.0)
    )
    cp_file = checkpoint_path or (results_dir / f"{mode_label}_checkpoint.json")

    rows: list[dict[str, Any]] = []
    blind_artifacts: list[dict[str, Any]] = []
    completed_keys: set[tuple[str, str]] = set()
    daily_counts: dict[str, int] = {"flash_lite": 0, "hydrogen": 0}
    if resume and cp_file.exists():
        cp_data = json.loads(cp_file.read_text(encoding="utf-8"))
        rows = list(cp_data.get("rows") or [])
        blind_artifacts = list(cp_data.get("blind_artifacts") or [])
        completed_keys = {(str(r["brief_id"]), str(r["config"])) for r in rows}
        if str(cp_data.get("daily_date_utc", "")) == run_date_utc:
            loaded_counts = cp_data.get("daily_counts") or {}
            daily_counts["flash_lite"] = int(loaded_counts.get("flash_lite", 0))
            daily_counts["hydrogen"] = int(loaded_counts.get("hydrogen", 0))

    all_configs = ["single_pass", "full_pipeline"]
    if configs_to_run:
        allowed = {c.strip() for c in configs_to_run if c.strip()}
        configs = [c for c in all_configs if c in allowed]
        if not configs:
            raise ValueError(f"Unsupported configs {configs_to_run}; expected 'single_pass' and/or 'full_pipeline'.")
    else:
        configs = all_configs

    csv_path = results_dir / f"{mode_label}_empty.csv"
    md_path = results_dir / f"{mode_label}_empty_summary.md"
    summary_md = ""
    plan_est = estimate_ea_live_plan(1, base_settings, max_flash_lite_rpd=max_flash_lite_rpd, max_hydrogen_rpd=max_hydrogen_rpd)

    try:
        for item in briefs:
            industry = item["industry"]
            default_pid = next((pid for pid, p in COMPANY_PROFILES.items() if p.industry_id == industry), "apex_ecommerce")
            profile_id = item.get("profile_id") or default_pid
            brief_configs = configs if configs_to_run else (configs if item.get("complete", True) else ["full_pipeline"])

            for config_name in brief_configs:
                if (item["id"], config_name) in completed_keys:
                    continue

                if normalized_mode == "live":
                    req_per_brief = plan_est["per_brief_calls"][config_name]
                    need_flash = int(req_per_brief["flash_lite_expected"])
                    need_h = int(req_per_brief["hydrogen_expected"])
                    if daily_counts["flash_lite"] >= max_flash_lite_rpd or (
                        daily_counts["flash_lite"] + need_flash > max_flash_lite_rpd
                    ):
                        _save_checkpoint(
                            cp_file,
                            daily_date=run_date_utc,
                            daily_counts=daily_counts,
                            rows=rows,
                            blind_artifacts=blind_artifacts,
                        )
                        raise RuntimeError(
                            f"Hard stop before {item['id']} ({config_name}): Flash Lite daily cap reached "
                            f"({daily_counts['flash_lite']}/{max_flash_lite_rpd}). Resume with --resume."
                        )
                    if need_h > 0 and (
                        daily_counts["hydrogen"] >= max_hydrogen_rpd
                        or daily_counts["hydrogen"] + need_h > max_hydrogen_rpd
                    ):
                        _save_checkpoint(
                            cp_file,
                            daily_date=run_date_utc,
                            daily_counts=daily_counts,
                            rows=rows,
                            blind_artifacts=blind_artifacts,
                        )
                        raise RuntimeError(
                            f"Hard stop before {item['id']} ({config_name}): Hydrogen daily cap reached "
                            f"({daily_counts['hydrogen']}/{max_hydrogen_rpd}). Resume with --resume."
                        )

                run_settings = StudioSettings(
                    gemini_api_key="" if normalized_mode == "demo" else base_settings.gemini_api_key,
                    gemini_model=base_settings.gemini_model,
                    gemini_pro_model=base_settings.gemini_pro_model,
                    reviewer_model=base_settings.reviewer_model,
                    gemini_embed_model=base_settings.gemini_embed_model,
                    llm_provider="mock" if normalized_mode == "demo" else "gemini",
                    demo_mode=(normalized_mode == "demo"),
                    enable_web_search=False,
                    pipeline_mode=eff_pipeline_mode,
                    max_output_tokens=base_settings.max_output_tokens,
                    arch_review_max_output_tokens=max(2048, int(base_settings.arch_review_max_output_tokens)),
                    thinking_level=base_settings.thinking_level,
                    llm_timeout_seconds=max(90.0, float(base_settings.llm_timeout_seconds)),
                    llm_max_retries=4 if normalized_mode == "live" else base_settings.llm_max_retries,
                    llm_retry_base_delay=15.0 if normalized_mode == "live" else base_settings.llm_retry_base_delay,
                    call_pace_seconds=effective_pace,
                    max_validation_rounds=base_settings.max_validation_rounds,
                    max_review_rounds=base_settings.max_review_rounds,
                    max_reviewer_calls_per_run=base_settings.max_reviewer_calls_per_run,
                    token_budget=base_settings.token_budget,
                    max_cost_usd=max_cost_usd,
                )

                t0 = time.perf_counter()
                try:
                    paused = run_ea_orchestration(
                        brief=item["text"],
                        industry_id=industry,
                        profile_id=profile_id,
                        settings=run_settings,
                        pipeline_mode=eff_pipeline_mode,  # type: ignore[arg-type]
                        require_human_checkpoints=True,
                    )
                    asked_questions = list(paused.get("clarifying_questions") or [])
                    reply_map = (
                        build_scripted_answers_for_questions(asked_questions, scripted_answers=scripted_answers)
                        if not item.get("complete", True)
                        else {}
                    )
                    asms = (paused.get("architecture_model") or {}).get("assumptions") or []
                    resumed = resume_ea_after_assumptions(
                        paused,
                        answers=reply_map or None,
                        confirmed_assumption_ids=[a["id"] for a in asms],
                        settings=run_settings,
                    )
                    if config_name == "single_pass":
                        final_state = run_ea_layers(
                            resumed,
                            settings=run_settings,
                            pipeline_mode=eff_pipeline_mode,  # type: ignore[arg-type]
                            enable_repair_loop=False,
                        )
                    else:
                        layered = run_ea_layers(
                            resumed,
                            settings=run_settings,
                            pipeline_mode=eff_pipeline_mode,  # type: ignore[arg-type]
                            enable_repair_loop=True,
                        )
                        final_state = run_ea_review_loop(layered, settings=run_settings)
                except Exception:
                    _save_checkpoint(
                        cp_file,
                        daily_date=run_date_utc,
                        daily_counts=daily_counts,
                        rows=rows,
                        blind_artifacts=blind_artifacts,
                    )
                    raise
                elapsed = time.perf_counter() - t0

                telemetry = list(final_state.get("agent_telemetry") or [])
                if normalized_mode == "live":
                    if any(str(t.get("mode", "")) == "mock" for t in telemetry):
                        raise RuntimeError("Live evaluation aborted: detected silent fallback to MOCK provider.")
                    allowed_models = {base_settings.gemini_model, base_settings.gemini_pro_model, base_settings.reviewer_model, "deterministic"}
                    for t in telemetry:
                        used_m = str(t.get("model", ""))
                        if used_m and used_m not in allowed_models:
                            raise RuntimeError(f"Live evaluation aborted: unexpected silent model switch to '{used_m}'.")

                row = compute_run_metrics(
                    final_state=dict(final_state),
                    brief_record=item,
                    config_name=config_name,
                    mode_label=mode_label,
                    settings=run_settings,
                    elapsed_s=elapsed,
                    generator_model=generator_model,
                    reviewer_model=reviewer_model,
                    embed_model=embed_model,
                    sdk_version=sdk_version,
                    run_date_utc=run_date_utc,
                    pipeline_mode=eff_pipeline_mode,
                )
                daily_counts["flash_lite"] += int(row["flash_lite_calls"])
                daily_counts["hydrogen"] += int(row["hydrogen_calls"])
                rows.append(row)
                blind_artifacts.append(
                    {
                        "brief_id": row["brief_id"],
                        "industry": row["industry"],
                        "profile_id": row["profile_id"],
                        "pipeline_mode": row["pipeline_mode"],
                        "config": row["config"],
                        "mode": row["mode"],
                        "review_score": row["review_score"],
                        "validator_issues_after": row["validator_issues_after"],
                        "requirement_coverage": row["requirement_coverage"],
                        "tokens": row["tokens"],
                        "cost_usd": row["cost_usd"],
                        "latency_s": row["latency_s"],
                        "architecture_model": final_state.get("architecture_model") or {},
                    }
                )
                completed_keys.add((item["id"], config_name))
                _save_checkpoint(
                    cp_file,
                    daily_date=run_date_utc,
                    daily_counts=daily_counts,
                    rows=rows,
                    blind_artifacts=blind_artifacts,
                )

                running_cost = round(sum(float(r["cost_usd"]) for r in rows), 6)
                if normalized_mode == "live" and max_cost_usd > 0 and running_cost > max_cost_usd:
                    raise RuntimeError(
                        f"Stopped live evaluation: running cost ${running_cost:.4f} exceeded cap ${max_cost_usd:.2f}."
                    )
                if normalized_mode == "live" and daily_counts["hydrogen"] >= max_hydrogen_rpd:
                    raise RuntimeError(
                        f"Hard stop after {item['id']} ({config_name}): Hydrogen daily limit reached "
                        f"({daily_counts['hydrogen']}/{max_hydrogen_rpd}). Resume with --resume."
                    )
                if normalized_mode == "live" and daily_counts["flash_lite"] >= max_flash_lite_rpd:
                    raise RuntimeError(
                        f"Hard stop after {item['id']} ({config_name}): Flash Lite daily limit reached "
                        f"({daily_counts['flash_lite']}/{max_flash_lite_rpd}). Resume with --resume."
                    )
    finally:
        if rows:
            ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
            prefix = "MOCK_" if normalized_mode == "demo" else "LIVE_"
            csv_path = results_dir / f"{prefix}{ts}.csv"
            md_path = results_dir / f"{prefix}{ts}_summary.md"
            with csv_path.open("w", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
                writer.writeheader()
                writer.writerows(rows)
            summary_md = build_summary_markdown(
                rows,
                mode_label=mode_label,
                timestamp=ts,
                metadata={
                    "generator_model": generator_model,
                    "reviewer_model": reviewer_model,
                    "embed_model": embed_model,
                    "sdk_version": sdk_version,
                    "run_date_utc": run_date_utc,
                    "pipeline_mode": eff_pipeline_mode,
                    "max_output_tokens": base_settings.max_output_tokens,
                    "thinking_level": base_settings.thinking_level,
                },
            )
            md_path.write_text(summary_md, encoding="utf-8")
            if write_blind_sheet and blind_artifacts:
                generate_blind_rating_sheet(
                    blind_artifacts,
                    sheet_path=blind_sheet_path,
                    key_path=blind_key_path,
                    header_label="MOCK" if normalized_mode == "demo" else "LIVE",
                )

    if normalized_mode == "live" and write_main_table and rows:
        main_csv_path.parent.mkdir(parents=True, exist_ok=True)
        with main_csv_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        main_md_path.write_text(summary_md, encoding="utf-8")

    return csv_path, md_path, rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Enterprise Architect AI evaluation harness.")
    parser.add_argument("--mode", choices=["demo", "live"], default="demo", help="Execution mode (default: demo).")
    parser.add_argument("--briefs", type=Path, default=DEFAULT_BRIEFS_PATH, help="Path to EA briefs JSONL.")
    parser.add_argument("--limit", type=int, default=None, help="Run only the first N briefs.")
    parser.add_argument("--brief-ids", type=str, default="", help="Comma-separated brief IDs to run.")
    parser.add_argument("--estimate-only", action="store_true", help="Print live-run call/token/cost/day plan and exit.")
    parser.add_argument("--blind-sheet", action="store_true", help="Generate blind rating_sheet.md + rating_key.json.")
    parser.add_argument("--pace-seconds", type=float, default=None, help="Seconds to wait between live LLM calls.")
    parser.add_argument("--max-cost-usd", type=float, default=0.60, help="Abort live run if cost exceeds cap.")
    parser.add_argument("--max-flash-lite-rpd", type=int, default=500, help="Daily request cap for Gemini 3.5 Flash Lite.")
    parser.add_argument("--max-hydrogen-rpd", type=int, default=18, help="Daily request cap for Gemini 4 Hydrogen (safety stop).")
    parser.add_argument("--pipeline-mode", choices=["mvp", "full"], default=None, help="Override PIPELINE_MODE.")
    parser.add_argument("--configs", type=str, default="", help="Comma-separated configs (single_pass,full_pipeline).")
    parser.add_argument("--resume", action="store_true", help="Resume from saved checkpoint without repeating runs.")
    parser.add_argument("--write-main", action="store_true", help="Write main live_results.csv (allowed only in --mode live).")
    args = parser.parse_args()

    ids = [b.strip() for b in args.brief_ids.split(",") if b.strip()] or None
    cfg_list = [c.strip() for c in args.configs.split(",") if c.strip()] or None
    briefs = load_briefs(args.briefs, limit=args.limit, brief_ids=ids)
    settings = StudioSettings()
    if args.pipeline_mode:
        settings.pipeline_mode = args.pipeline_mode

    if args.estimate_only:
        plan = estimate_ea_live_plan(
            len(briefs),
            settings,
            max_flash_lite_rpd=args.max_flash_lite_rpd,
            max_hydrogen_rpd=args.max_hydrogen_rpd,
            max_cost_usd=args.max_cost_usd,
        )
        print(json.dumps(plan, indent=2))
        return

    csv_path, md_path, rows = run_eval_suite(
        mode=args.mode,
        briefs_path=args.briefs,
        limit=args.limit,
        brief_ids=ids,
        write_main_table=args.write_main,
        write_blind_sheet=args.blind_sheet,
        pace_seconds=args.pace_seconds,
        max_cost_usd=args.max_cost_usd,
        max_flash_lite_rpd=args.max_flash_lite_rpd,
        max_hydrogen_rpd=args.max_hydrogen_rpd,
        pipeline_mode=args.pipeline_mode,
        configs_to_run=cfg_list,
        resume=args.resume,
    )
    print(f"Wrote {len(rows)} EA eval rows to {csv_path}")
    print(f"Wrote EA summary to {md_path}")


if __name__ == "__main__":
    main()
