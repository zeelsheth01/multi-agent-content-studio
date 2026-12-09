"""EA golden dataset validator runner, blind rating sheet generator, and judge calibration CLI."""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import re
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from studio.config import StudioSettings  # noqa: E402
from studio.ea.exporter import render_architecture_blueprint_markdown  # noqa: E402
from studio.ea.schemas import ArchitectureModel  # noqa: E402
from studio.ea.validators import validate_architecture_model  # noqa: E402

GOLDEN_CASES_PATH = ROOT_DIR / "evals" / "golden_cases.jsonl"
HUMAN_RATINGS_PATH = ROOT_DIR / "evals" / "human_ratings.csv"
RESULTS_DIR = ROOT_DIR / "evals" / "results"
BLIND_SHEET_PATH = ROOT_DIR / "evals" / "rating_sheet.md"
BLIND_KEY_PATH = ROOT_DIR / "evals" / "rating_key.json"
MIN_HUMAN_RATINGS = 10

HUMAN_RUBRIC_COLUMNS = (
    "coherence",
    "tradeoff_rigor",
    "security_depth",
    "clarity",
    "assumption_completeness",
)


def _average_ranks(values: list[float]) -> list[float]:
    """Compute 1-based average ranks for Spearman correlation with tie handling."""
    indexed = sorted(enumerate(values), key=lambda pair: pair[1])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(indexed):
        j = i
        while j + 1 < len(indexed) and indexed[j + 1][1] == indexed[i][1]:
            j += 1
        avg_rank = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[indexed[k][0]] = avg_rank
        i = j + 1
    return ranks


def rescale_human_1_to_5(score: float) -> float:
    """Rescale human rubric score from [1, 5] linearly to [0, 1]."""
    return round((score - 1.0) / 4.0, 6)


def rescale_judge_1_to_10(score: float) -> float:
    """Rescale LLM judge score from [1, 10] linearly to [0, 1]."""
    return round((score - 1.0) / 9.0, 6)


def pearson_r(xs: list[float], ys: list[float]) -> float:
    """Compute Pearson correlation coefficient using Python stdlib."""
    if len(xs) != len(ys) or len(xs) < 2:
        return 0.0
    mx = statistics.mean(xs)
    my = statistics.mean(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den_x = math.sqrt(sum((x - mx) ** 2 for x in xs))
    den_y = math.sqrt(sum((y - my) ** 2 for y in ys))
    if den_x == 0.0 or den_y == 0.0:
        return 0.0
    return round(num / (den_x * den_y), 4)


def spearman_rho(xs: list[float], ys: list[float]) -> float:
    """Compute Spearman rank correlation coefficient with tie handling."""
    if len(xs) != len(ys) or len(xs) < 2:
        return 0.0
    return pearson_r(_average_ranks(xs), _average_ranks(ys))


def mean_absolute_error(preds: list[float], targets: list[float]) -> float:
    """Compute Mean Absolute Error (MAE)."""
    if len(preds) != len(targets) or not preds:
        return 0.0
    return round(sum(abs(p - t) for p, t in zip(preds, targets)) / len(preds), 4)


def mean_bias(judge_scores: list[float], human_scores: list[float]) -> float:
    """Compute systematic judge bias: mean(judge - human)."""
    if len(judge_scores) != len(human_scores) or not judge_scores:
        return 0.0
    return round(sum(j - h for j, h in zip(judge_scores, human_scores)) / len(judge_scores), 4)


def pass_fail_agreement(judge_pass: list[bool], human_pass: list[bool]) -> float:
    """Compute exact binary agreement proportion."""
    if len(judge_pass) != len(human_pass) or not judge_pass:
        return 0.0
    matches = sum(1 for j, h in zip(judge_pass, human_pass) if j == h)
    return round(matches / len(judge_pass), 4)


def cohens_kappa(judge_pass: list[bool], human_pass: list[bool]) -> float:
    """Compute Cohen's kappa for binary pass/fail verdicts."""
    n = len(judge_pass)
    if n != len(human_pass) or n == 0:
        return 0.0
    tp = sum(1 for j, h in zip(judge_pass, human_pass) if j and h)
    tn = sum(1 for j, h in zip(judge_pass, human_pass) if not j and not h)
    fp = sum(1 for j, h in zip(judge_pass, human_pass) if j and not h)
    fn = sum(1 for j, h in zip(judge_pass, human_pass) if not j and h)

    po = (tp + tn) / n
    p_judge_pos = (tp + fp) / n
    p_human_pos = (tp + fn) / n
    p_judge_neg = (tn + fn) / n
    p_human_neg = (tn + fp) / n
    pe = p_judge_pos * p_human_pos + p_judge_neg * p_human_neg
    if pe >= 1.0:
        return 1.0 if po == 1.0 else 0.0
    return round((po - pe) / (1.0 - pe), 4)


def load_golden_cases(path: Path = GOLDEN_CASES_PATH) -> list[dict[str, Any]]:
    """Load synthetic EA golden validation cases from JSONL."""
    lines = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    return [json.loads(ln) for ln in lines]


def _issue_signature(validator_name: str, element_ids: list[str]) -> tuple[str, tuple[str, ...]]:
    return (str(validator_name).strip(), tuple(sorted(str(e).strip() for e in element_ids if str(e).strip())))


def run_golden_checks(
    *,
    mode: str = "demo",
    golden_path: Path = GOLDEN_CASES_PATH,
) -> dict[str, Any]:
    """Run synthetic EA golden models through deterministic validators and compute precision/recall."""
    normalized = mode.strip().lower()
    if normalized not in {"demo", "live"}:
        raise ValueError(f"Unsupported mode '{mode}'. Use 'demo' or 'live'.")

    if normalized == "live":
        cfg = StudioSettings()
        if not cfg.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY is required for --mode live.")

    cases = load_golden_cases(golden_path)
    mode_label = "MOCK" if normalized == "demo" else "LIVE"

    tp_total = 0
    fp_total = 0
    fn_total = 0
    exact_case_matches = 0
    rows: list[dict[str, Any]] = []

    for case in cases:
        model = ArchitectureModel.model_validate(case["model"])
        report = validate_architecture_model(model, stage="full", use_mermaid_cli=False)
        actual_sigs = {_issue_signature(i.validator_name, i.element_ids) for i in report.issues}
        expected_sigs = {
            _issue_signature(e["validator_name"], list(e.get("element_ids") or []))
            for e in (case.get("expected_issues") or [])
        }
        tp = len(actual_sigs & expected_sigs)
        fp = len(actual_sigs - expected_sigs)
        fn = len(expected_sigs - actual_sigs)
        tp_total += tp
        fp_total += fp
        fn_total += fn

        exact = actual_sigs == expected_sigs
        if exact:
            exact_case_matches += 1

        rows.append(
            {
                "case_id": case["case_id"],
                "category": case["category"],
                "industry": model.industry,
                "mode": mode_label,
                "expected_count": len(expected_sigs),
                "actual_count": len(actual_sigs),
                "tp": tp,
                "fp": fp,
                "fn": fn,
                "exact_match": exact,
                "passed_validation": report.passed,
                "expected_pass": len(expected_sigs) == 0,
            }
        )

    precision = round(tp_total / (tp_total + fp_total), 4) if (tp_total + fp_total) else 1.0
    recall = round(tp_total / (tp_total + fn_total), 4) if (tp_total + fn_total) else 1.0
    n = len(rows)
    return {
        "mode": mode_label,
        "n": n,
        "tp": tp_total,
        "fp": fp_total,
        "fn": fn_total,
        "validator_precision": precision,
        "validator_recall": recall,
        "exact_case_matches": exact_case_matches,
        "exact_case_accuracy": round(exact_case_matches / n, 4) if n else 0.0,
        "rows": rows,
    }


def _load_completed_human_ratings(path: Path) -> list[dict[str, Any]]:
    """Load completed human ratings rows (requires rubric dims or overall 1..5)."""
    if not path.exists():
        return []
    completed: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            dim_vals: list[float] = []
            for col in HUMAN_RUBRIC_COLUMNS:
                raw_col = (row.get(col) or "").strip()
                if raw_col:
                    try:
                        dim_vals.append(float(raw_col))
                    except ValueError:
                        dim_vals = []
                        break
            if len(dim_vals) == len(HUMAN_RUBRIC_COLUMNS):
                human_1_to_5 = round(statistics.mean(dim_vals), 4)
            else:
                raw_overall = (row.get("overall_quality_1_to_5") or "").strip()
                if not raw_overall:
                    continue
                try:
                    human_1_to_5 = float(raw_overall)
                except ValueError:
                    continue

            approve_raw = (row.get("approve_yes_no") or "").strip().lower()
            human_pass = approve_raw in {"yes", "y", "true", "1"} if approve_raw else (human_1_to_5 >= 4.0)
            completed.append(
                {
                    "brief_id": (row.get("brief_id") or "").strip(),
                    "config": (row.get("config") or "full_pipeline").strip(),
                    "human_score_1_to_5": human_1_to_5,
                    "human_score_0_to_1": rescale_human_1_to_5(human_1_to_5),
                    "human_pass": human_pass,
                }
            )
    return completed


def _load_eval_lookup(results_dir: Path, eval_csv: Path | None = None) -> tuple[dict[tuple[str, str], dict[str, Any]], str]:
    lookup: dict[tuple[str, str], dict[str, Any]] = {}
    files: list[Path]
    if eval_csv is not None:
        files = [eval_csv] if eval_csv.exists() else []
    else:
        live_files = sorted(
            list(results_dir.glob("LIVE_*.csv")) + list(results_dir.glob("live_*.csv")),
            reverse=True,
        )
        files = live_files if live_files else sorted(results_dir.glob("MOCK_*.csv"), reverse=True)

    source_name = files[0].name if files else "none"
    if files:
        with files[0].open("r", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                key = ((row.get("brief_id") or "").strip(), (row.get("config") or "full_pipeline").strip())
                lookup[key] = row
    return lookup, source_name


def calibrate_against_human_ratings(
    *,
    human_ratings_path: Path = HUMAN_RATINGS_PATH,
    results_dir: Path = RESULTS_DIR,
    eval_csv: Path | None = None,
    judge_pass_threshold: float = 8.0,
) -> dict[str, Any]:
    """Join completed human ratings with EA eval CSVs and compute rescaled (0..1) calibration stats."""
    human_rows = _load_completed_human_ratings(human_ratings_path)
    if len(human_rows) < MIN_HUMAN_RATINGS:
        return {
            "enough_ratings": False,
            "message": "not enough human ratings",
            "n": len(human_rows),
            "required": MIN_HUMAN_RATINGS,
        }

    eval_lookup, eval_source = _load_eval_lookup(results_dir, eval_csv=eval_csv)
    judge_01: list[float] = []
    human_01: list[float] = []
    judge_pass: list[bool] = []
    human_pass: list[bool] = []

    for hr in human_rows:
        matched = eval_lookup.get((hr["brief_id"], hr["config"]))
        if not matched:
            continue
        raw_j = matched.get("review_score")
        if raw_j in (None, ""):
            continue
        j_1_to_10 = float(raw_j)
        judge_01.append(rescale_judge_1_to_10(j_1_to_10))
        human_01.append(float(hr["human_score_0_to_1"]))
        judge_pass.append(j_1_to_10 >= judge_pass_threshold)
        human_pass.append(bool(hr["human_pass"]))

    n = len(judge_01)
    if n < MIN_HUMAN_RATINGS:
        return {
            "enough_ratings": False,
            "message": "not enough human ratings",
            "n": n,
            "required": MIN_HUMAN_RATINGS,
        }

    return {
        "enough_ratings": True,
        "n": n,
        "eval_source": eval_source,
        "pearson_r": pearson_r(judge_01, human_01),
        "spearman_rho": spearman_rho(judge_01, human_01),
        "mae": mean_absolute_error(judge_01, human_01),
        "mean_bias": mean_bias(judge_01, human_01),
        "pass_fail_agreement": pass_fail_agreement(judge_pass, human_pass),
        "cohens_kappa": cohens_kappa(judge_pass, human_pass),
    }


_FORBIDDEN_BLIND_RE = re.compile(
    r"\b(?:validators?|scores?|single_pass|full_pipeline|MOCK|repair_history|"
    r"gemini-3\.5-flash-lite|gemini-4-hydrogen|gemini-embedding-001|gemini-3\.1-flash-image)\b",
    re.IGNORECASE,
)

_STRIP_BLIND_SECTIONS = {
    "Status Summary",
    "Architecture Review",
    "Appendix: Run Telemetry & History",
}


def render_blind_blueprint_body(item: dict[str, Any]) -> str:
    """Render full Markdown blueprint with zero status/review/repair/model/config leaks."""
    model = ArchitectureModel.model_validate(item["architecture_model"])
    blind_state: dict[str, Any] = {
        "run_id": "blinded",
        "industry_id": model.industry,
        "profile_id": item.get("profile_id") or model.industry,
        "audience_mode": "both",
        "pipeline_mode": item.get("pipeline_mode") or "full",
        "architecture_model": model.model_dump(),
        "open_questions": [],
        "ready_for_export": True,
        "checkpoint_stage": "completed",
        "final_approval_record": {"decision": "approve"},
    }
    raw_md, _diags, _val, _rev = render_architecture_blueprint_markdown(
        blind_state,  # type: ignore[arg-type]
        audience_mode="both",
        settings=StudioSettings(demo_mode=True, gemini_api_key=""),
    )

    kept_lines: list[str] = [
        f"**Industry:** `{model.industry}` | **Organization:** {model.company_name or 'Synthetic Organization'}",
        "",
    ]
    current_section: str | None = None
    in_mermaid = False
    for line in raw_md.splitlines():
        if line.startswith("```mermaid"):
            in_mermaid = True
        elif in_mermaid and line.strip() == "```":
            in_mermaid = False

        if not in_mermaid and line.startswith("## "):
            current_section = line[3:].strip()
            if current_section in _STRIP_BLIND_SECTIONS:
                continue
            kept_lines.append("### " + current_section)
            continue

        if current_section is None:
            # Drop top watermark banner and run/model metadata lines completely
            continue
        if current_section in _STRIP_BLIND_SECTIONS:
            continue
        if line.startswith("- **Baseline Security Checklist Coverage:**"):
            continue
        if line.startswith("- **Deterministic Requirement Coverage:**"):
            continue

        if not in_mermaid and line.startswith("### "):
            line = "#### " + line[4:]
        kept_lines.append(_FORBIDDEN_BLIND_RE.sub("[redacted]", line))

    return "\n".join(kept_lines).strip()


def generate_blind_rating_sheet(
    artifacts: list[dict[str, Any]],
    *,
    sheet_path: Path = BLIND_SHEET_PATH,
    key_path: Path = BLIND_KEY_PATH,
    seed: int | None = None,
    header_label: str | None = None,
) -> tuple[Path, Path]:
    """Write randomized full blueprints (NO status/review/repair/model/config leaks) + separate key."""
    rng = random.Random(seed)
    shuffled = list(artifacts)
    rng.shuffle(shuffled)

    del header_label  # Keep rating sheet free of execution-mode hints (MOCK/LIVE)
    sheet_lines = [
        "# Blind Human Architecture Rating Sheet",
        "",
        "Rate each blinded sample independently in `evals/human_ratings.csv` across coherence, tradeoff_rigor, security_depth, clarity, and assumption_completeness (1 to 5).",
        "",
    ]
    key_records: list[dict[str, Any]] = []

    for idx, item in enumerate(shuffled, start=1):
        sample_label = f"Sample {chr(64 + idx) if idx <= 26 else idx}"
        blueprint_body = render_blind_blueprint_body(item)

        sheet_lines.extend(
            [
                "---",
                f"## {sample_label}",
                "",
                blueprint_body,
                "",
            ]
        )

        key_records.append(
            {
                "sample_id": sample_label,
                "brief_id": item["brief_id"],
                "industry": item["industry"],
                "config": item["config"],
                "mode": item["mode"],
                "review_score": item["review_score"],
                "validator_issues_after": item["validator_issues_after"],
                "requirement_coverage": item["requirement_coverage"],
                "tokens": item["tokens"],
                "cost_usd": item["cost_usd"],
                "latency_s": item["latency_s"],
            }
        )

    sheet_path.parent.mkdir(parents=True, exist_ok=True)
    key_path.parent.mkdir(parents=True, exist_ok=True)
    sheet_path.write_text("\n".join(sheet_lines), encoding="utf-8")
    key_path.write_text(json.dumps(key_records, indent=2), encoding="utf-8")
    return sheet_path, key_path


def format_calibration_markdown(
    golden_summary: dict[str, Any],
    human_cal: dict[str, Any],
    *,
    timestamp: str,
) -> str:
    """Format golden validator check metrics + human judge calibration Markdown report."""
    mode = golden_summary["mode"]
    n_golden = golden_summary["n"]
    lines = [
        f"# {'MOCK ' if mode == 'MOCK' else ''}EA Golden Validator & Judge Calibration Report ({timestamp})",
        "",
        "> **Dataset Notice:** `evals/golden_cases.jsonl` contains **synthetic test cases, not human-validated**.",
        "> **Sample Size Notice:** Statistical results on fewer than 30 samples (`n < 30`) are only indicative.",
        "",
        f"- **Execution Mode:** `{mode}`",
        f"- **Golden Cases Evaluated:** `n={n_golden}`",
        f"- **Validator Issue Precision:** `{golden_summary['validator_precision']:.4f}` (`n={n_golden}`, TP={golden_summary['tp']}, FP={golden_summary['fp']})",
        f"- **Validator Issue Recall:** `{golden_summary['validator_recall']:.4f}` (`n={n_golden}`, TP={golden_summary['tp']}, FN={golden_summary['fn']})",
        f"- **Exact Case Match Rate:** {golden_summary['exact_case_matches']}/{n_golden} ({golden_summary['exact_case_accuracy']:.1%}, `n={n_golden}`)",
        "",
        "| Case ID | Category | Industry | Exp Issues | Act Issues | TP | FP | FN | Exact Match |",
        "| --- | --- | --- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in golden_summary["rows"]:
        lines.append(
            f"| `{r['case_id']}` | {r['category']} | {r['industry']} | {r['expected_count']} | {r['actual_count']} | "
            f"{r['tp']} | {r['fp']} | {r['fn']} | {r['exact_match']} |"
        )

    lines.extend(["", "## Human Judge Calibration", ""])
    if not human_cal.get("enough_ratings"):
        lines.append(
            f"**Status:** `{human_cal['message']}` (`n={human_cal['n']}`, minimum `{human_cal['required']}` completed rows required in `evals/human_ratings.csv`)."
        )
    else:
        n_cal = human_cal["n"]
        lines.extend(
            [
                f"- **Joined Eval Source:** `{human_cal['eval_source']}` (`n={n_cal}`)",
                "- **Scale Normalization:** Human `1..5` -> `[0, 1]` via `(h - 1) / 4`; Judge `1..10` -> `[0, 1]` via `(j - 1) / 9`.",
                "- **Pass Thresholds:** Human `>= 4.0` (`/5`) vs. Judge `>= 8.0` (`/10`).",
                "",
                "| Calibration Metric | Value | Samples (`n`) |",
                "| --- | :---: | :---: |",
                f"| Pearson `r` (0..1 rescaled) | {human_cal['pearson_r']:.4f} | `n={n_cal}` |",
                f"| Spearman `rho` (Rank Correlation) | {human_cal['spearman_rho']:.4f} | `n={n_cal}` |",
                f"| MAE (0..1 rescaled) | {human_cal['mae']:.4f} | `n={n_cal}` |",
                f"| Mean Bias (`judge_01 - human_01`) | {human_cal['mean_bias']:+.4f} | `n={n_cal}` |",
                f"| Binary Pass/Fail Agreement | {human_cal['pass_fail_agreement']:.1%} | `n={n_cal}` |",
                f"| Cohen's `kappa` | {human_cal['cohens_kappa']:.4f} | `n={n_cal}` |",
            ]
        )

    return "\n".join(lines) + "\n"


def run_calibration_cli(
    *,
    mode: str = "demo",
    golden_path: Path = GOLDEN_CASES_PATH,
    human_ratings_path: Path = HUMAN_RATINGS_PATH,
    results_dir: Path = RESULTS_DIR,
    eval_csv: Path | None = None,
) -> tuple[Path, dict[str, Any], dict[str, Any]]:
    """Run EA golden validator checks + human judge calibration and write Markdown report."""
    golden_summary = run_golden_checks(mode=mode, golden_path=golden_path)
    human_cal = calibrate_against_human_ratings(
        human_ratings_path=human_ratings_path,
        results_dir=results_dir,
        eval_csv=eval_csv,
    )
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    results_dir.mkdir(parents=True, exist_ok=True)
    prefix = "MOCK_" if golden_summary["mode"] == "MOCK" else ""
    out_path = results_dir / f"{prefix}calibration_{ts}.md"
    report_md = format_calibration_markdown(golden_summary, human_cal, timestamp=ts)
    out_path.write_text(report_md, encoding="utf-8")
    return out_path, golden_summary, human_cal


def main() -> None:
    parser = argparse.ArgumentParser(description="Run EA golden validator checks and human judge calibration.")
    parser.add_argument("--mode", choices=["demo", "live"], default="demo", help="Execution mode (default: demo).")
    parser.add_argument("--golden", type=Path, default=GOLDEN_CASES_PATH, help="Path to golden_cases.jsonl.")
    parser.add_argument("--human-ratings", type=Path, default=HUMAN_RATINGS_PATH, help="Path to human_ratings.csv.")
    parser.add_argument("--eval-csv", type=Path, default=None, help="Optional specific eval CSV to join.")
    args = parser.parse_args()

    out_path, golden_summary, human_cal = run_calibration_cli(
        mode=args.mode,
        golden_path=args.golden,
        human_ratings_path=args.human_ratings,
        eval_csv=args.eval_csv,
    )
    if not human_cal.get("enough_ratings"):
        print(f"{human_cal['message']} (n={human_cal['n']}, fewer than 30 samples is only indicative)")
    print(f"Wrote calibration report to {out_path}")
    print(
        f"Golden validators: precision={golden_summary['validator_precision']:.4f}, "
        f"recall={golden_summary['validator_recall']:.4f}, "
        f"exact={golden_summary['exact_case_matches']}/{golden_summary['n']} "
        f"(n={golden_summary['n']}, mode={golden_summary['mode']})"
    )


if __name__ == "__main__":
    main()
