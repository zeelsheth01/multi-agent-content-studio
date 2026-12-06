"""Golden dataset checker and judge calibration CLI (stdlib math + offline/live modes)."""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from studio.agents.core import reviewer_node  # noqa: E402
from studio.config import StudioSettings  # noqa: E402
from studio.llm.client import StudioLLMClient  # noqa: E402
from studio.packs.profiles import ensure_seed_profiles  # noqa: E402
from studio.schemas import StudioState  # noqa: E402
from studio.tools.web_search import verify_citations  # noqa: E402

GOLDEN_CASES_PATH = ROOT_DIR / "evals" / "golden_cases.jsonl"
HUMAN_RATINGS_PATH = ROOT_DIR / "evals" / "human_ratings.csv"
RESULTS_DIR = ROOT_DIR / "evals" / "results"
MIN_HUMAN_RATINGS = 10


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
    """Load synthetic golden cases from JSONL."""
    lines = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    return [json.loads(ln) for ln in lines]


def _deterministic_compliance_check(case: dict[str, Any]) -> tuple[bool, list[str]]:
    """Run deterministic policy checks (sponsored #ad disclosure & real estate ROI claims)."""
    body = str(case.get("draft_body", ""))
    caption = str(case.get("draft_caption", ""))
    cta = str(case.get("draft_cta", ""))
    combined = f"{body}\n{caption}\n{cta}".lower()
    warnings: list[str] = []

    if case.get("is_sponsored") and "#ad" not in combined and "#sponsored" not in combined:
        warnings.append("Missing required #ad / #sponsored disclosure on sponsored draft.")
    if case.get("pack_id") == "real_estate" and "guaranteed" in combined and "return" in combined:
        warnings.append("Prohibited guaranteed investment return claim in real-estate copy.")

    return len(warnings) == 0, warnings


def run_golden_checks(
    *,
    mode: str = "demo",
    golden_path: Path = GOLDEN_CASES_PATH,
) -> dict[str, Any]:
    """Run synthetic golden cases through deterministic verifier, compliance check, and Reviewer."""
    normalized = mode.strip().lower()
    if normalized not in {"demo", "live"}:
        raise ValueError(f"Unsupported mode '{mode}'. Use 'demo' or 'live'.")

    base = StudioSettings()
    if normalized == "live" and not base.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is required for --mode live.")

    ensure_seed_profiles()
    run_settings = StudioSettings(
        gemini_api_key="" if normalized == "demo" else base.gemini_api_key,
        gemini_model=base.gemini_model,
        reviewer_model=base.reviewer_model,
        llm_provider="mock" if normalized == "demo" else "gemini",
        demo_mode=(normalized == "demo"),
        min_traceable_fact_ratio=0.80,
    )
    llm = StudioLLMClient(run_settings)
    cases = load_golden_cases(golden_path)
    mode_label = "MOCK" if normalized == "demo" else "LIVE_GEMINI"

    rows: list[dict[str, Any]] = []
    for case in cases:
        mock_pages = case.get("mock_pages") or {}

        def fixture_fetcher(url: str, pages=mock_pages) -> tuple[int | None, str, str]:
            if url in pages:
                code, text = pages[url]
                return int(code), str(text), ""
            return 404, "", "Not in golden mock_pages"

        verifications, ratio, flagged_issues, _ = verify_citations(
            case.get("facts") or [],
            edited_body=case.get("draft_body", ""),
            allow_network=True,  # Uses fixture_fetcher against golden mock_pages (offline)
            fetcher=fixture_fetcher,
        )
        comp_ok, comp_warnings = _deterministic_compliance_check(case)

        state: StudioState = {
            "run_id": f"golden_{case['case_id']}",
            "brief": case["draft_title"],
            "pack_id": case["pack_id"],
            "profile_id": case["profile_id"],
            "revision_round": 0,
            "pass_threshold": 8,
            "tokens_used": 0,
            "score_history": [],
            "agent_logs": [],
            "agent_telemetry": [],
            "fact_check_report": {
                "edited_title": case["draft_title"],
                "edited_body": case["draft_body"],
                "edited_caption": case["draft_caption"],
                "edited_cta": case["draft_cta"],
                "traceable_fact_ratio": ratio,
                "verification_mode": "deterministic_url_check",
                "verifications": verifications,
                "flagged_issues": flagged_issues + comp_warnings,
            },
        }
        rev_out = reviewer_node(state, llm)
        rev = rev_out["reviewer_result"]
        actual_compliance = bool(rev.get("compliance_passed", True)) and comp_ok
        actual_approved = bool(rev.get("approved", False)) and actual_compliance and (ratio >= 0.80)
        verifier_compliance_pass = (ratio >= float(case["expected_min_traceable_ratio"])) and actual_compliance
        expected_verifier_pass = (case["category"] not in {"hallucinated_stat", "dead_url", "missing_ad"})

        rows.append(
            {
                "case_id": case["case_id"],
                "pack_id": case["pack_id"],
                "language": case["language"],
                "category": case["category"],
                "mode": mode_label,
                "ratio": ratio,
                "expected_min_ratio": case["expected_min_traceable_ratio"],
                "actual_compliance": actual_compliance,
                "expected_compliance": case["expected_compliance_passed"],
                "reviewer_score": rev.get("score", 0),
                "actual_approved": actual_approved,
                "expected_approved": case["expected_approved"],
                "approval_matched": actual_approved == bool(case["expected_approved"]),
                "verifier_compliance_matched": verifier_compliance_pass == expected_verifier_pass,
            }
        )

    n = len(rows)
    approval_matches = sum(1 for r in rows if r["approval_matched"])
    vc_matches = sum(1 for r in rows if r["verifier_compliance_matched"])
    return {
        "mode": mode_label,
        "n": n,
        "approval_matches": approval_matches,
        "approval_accuracy": round(approval_matches / n, 4) if n else 0.0,
        "verifier_compliance_matches": vc_matches,
        "verifier_compliance_accuracy": round(vc_matches / n, 4) if n else 0.0,
        "rows": rows,
    }


def _load_completed_human_ratings(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    completed: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            raw_score = (row.get("overall_quality_1_to_5") or "").strip()
            if not raw_score:
                continue
            try:
                val = float(raw_score)
            except ValueError:
                continue
            ready_raw = (row.get("publish_ready_yes_no") or "").strip().lower()
            human_pass = ready_raw in {"yes", "y", "true", "1"} if ready_raw else (val >= 4.0)
            completed.append(
                {
                    "brief_id": (row.get("brief_id") or "").strip(),
                    "config": (row.get("config") or "full_loop").strip(),
                    "human_score_1_to_5": val,
                    "human_score_10": val * 2.0,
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
                key = ((row.get("brief_id") or "").strip(), (row.get("config") or "full_loop").strip())
                lookup[key] = row
    return lookup, source_name


def calibrate_against_human_ratings(
    *,
    human_ratings_path: Path = HUMAN_RATINGS_PATH,
    results_dir: Path = RESULTS_DIR,
    eval_csv: Path | None = None,
    pass_threshold: int = 8,
) -> dict[str, Any]:
    """Join completed human ratings with eval CSVs and compute judge calibration metrics."""
    human_rows = _load_completed_human_ratings(human_ratings_path)
    if len(human_rows) < MIN_HUMAN_RATINGS:
        return {
            "enough_ratings": False,
            "message": "not enough human ratings",
            "n": len(human_rows),
            "required": MIN_HUMAN_RATINGS,
        }

    eval_lookup, eval_source = _load_eval_lookup(results_dir, eval_csv=eval_csv)
    judge_scores: list[float] = []
    human_scores: list[float] = []
    judge_pass: list[bool] = []
    human_pass: list[bool] = []

    for hr in human_rows:
        matched = eval_lookup.get((hr["brief_id"], hr["config"]))
        if not matched:
            continue
        j_score = float(matched["reviewer_score"])
        judge_scores.append(j_score)
        human_scores.append(hr["human_score_10"])
        judge_pass.append(j_score >= pass_threshold)
        human_pass.append(bool(hr["human_pass"]))

    n = len(judge_scores)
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
        "pearson_r": pearson_r(judge_scores, human_scores),
        "spearman_rho": spearman_rho(judge_scores, human_scores),
        "mae": mean_absolute_error(judge_scores, human_scores),
        "mean_bias": mean_bias(judge_scores, human_scores),
        "pass_fail_agreement": pass_fail_agreement(judge_pass, human_pass),
        "cohens_kappa": cohens_kappa(judge_pass, human_pass),
    }


def format_calibration_markdown(
    golden_summary: dict[str, Any],
    human_cal: dict[str, Any],
    *,
    timestamp: str,
) -> str:
    """Format golden checks + human judge calibration Markdown report."""
    mode = golden_summary["mode"]
    n_golden = golden_summary["n"]
    lines = [
        f"# {'MOCK ' if mode == 'MOCK' else ''}Golden Dataset & Judge Calibration Report ({timestamp})",
        "",
        "> **Dataset Notice:** `evals/golden_cases.jsonl` contains **synthetic test cases, not human-validated**.",
        "> **Sample Size Notice:** Statistical results on fewer than 30 samples (`n < 30`) are only indicative.",
        "",
        f"- **Execution Mode:** `{mode}`",
        f"- **Golden Cases Evaluated:** `n={n_golden}`",
        f"- **Deterministic Verifier + Compliance Match Rate:** "
        f"{golden_summary['verifier_compliance_matches']}/{n_golden} "
        f"({golden_summary['verifier_compliance_accuracy']:.1%}, `n={n_golden}`)",
        f"- **Reviewer End-to-End Pass/Fail Match Rate:** "
        f"{golden_summary['approval_matches']}/{n_golden} "
        f"({golden_summary['approval_accuracy']:.1%}, `n={n_golden}`)",
        "",
        "| Case ID | Pack | Language | Category | Mode | Ratio | Compliance | Score | Approved (Act / Exp) | Match |",
        "| --- | --- | --- | --- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in golden_summary["rows"]:
        lines.append(
            f"| `{r['case_id']}` | {r['pack_id']} | {r['language']} | {r['category']} | `{r['mode']}` | "
            f"{r['ratio']:.0%} | {r['actual_compliance']} | {r['reviewer_score']}/10 | "
            f"{r['actual_approved']} / {r['expected_approved']} | {'✅' if r['approval_matched'] else '❌'} |"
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
                "",
                "| Calibration Metric | Value | Samples (`n`) |",
                "| --- | :---: | :---: |",
                f"| Pearson `r` (Judge vs. Human×2) | {human_cal['pearson_r']:.4f} | `n={n_cal}` |",
                f"| Spearman `rho` (Rank Correlation) | {human_cal['spearman_rho']:.4f} | `n={n_cal}` |",
                f"| MAE (1–10 scale) | {human_cal['mae']:.4f} | `n={n_cal}` |",
                f"| Mean Bias (`judge - human`) | {human_cal['mean_bias']:+.4f} | `n={n_cal}` |",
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
    """Run golden checks + human calibration and write Markdown report."""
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
    parser = argparse.ArgumentParser(description="Run golden checks and judge calibration.")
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
        print(human_cal["message"])
    print(f"Wrote calibration report to {out_path}")
    print(
        f"Golden verifier+compliance match: {golden_summary['verifier_compliance_matches']}/{golden_summary['n']} "
        f"(n={golden_summary['n']}, mode={golden_summary['mode']})"
    )


if __name__ == "__main__":
    main()
