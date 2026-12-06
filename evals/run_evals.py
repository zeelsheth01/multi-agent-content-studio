"""Evaluation harness comparing (a) single-pass vs. (b) full review loop across 20 briefs."""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from studio.config import StudioSettings  # noqa: E402
from studio.graph.workflow import run_core_ideation  # noqa: E402
from studio.packs.profiles import ensure_seed_profiles  # noqa: E402
from studio.schemas import PackId  # noqa: E402

DEFAULT_BRIEFS_PATH = ROOT_DIR / "evals" / "briefs.jsonl"
RESULTS_DIR = ROOT_DIR / "evals" / "results"
MAIN_LIVE_RESULTS_CSV = RESULTS_DIR / "live_results.csv"
MAIN_LIVE_SUMMARY_MD = RESULTS_DIR / "live_summary.md"

CSV_FIELDS = [
    "brief_id",
    "pack_id",
    "profile_id",
    "language",
    "config",
    "mode",
    "reviewer_score",
    "voice_match_score",
    "verified_traceable_ratio",
    "revisions_used",
    "tokens",
    "cost_usd",
    "latency_s",
]


def load_briefs(briefs_path: Path, limit: int | None = None) -> list[dict[str, Any]]:
    """Load evaluation briefs from JSONL."""
    lines = [ln.strip() for ln in briefs_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    briefs = [json.loads(ln) for ln in lines]
    if limit is not None and limit > 0:
        return briefs[:limit]
    return briefs


def estimate_live_budget(num_briefs: int, settings: StudioSettings) -> dict[str, Any]:
    """Estimate token and USD cost for running `num_briefs` in both (a) and (b) live configs."""
    # Approx: single_pass (~6 agents = ~7,500 tokens), full_loop (~2 rounds = ~12,500 tokens)
    est_tokens_single = num_briefs * 7500
    est_tokens_loop = num_briefs * 12500
    total_tokens = est_tokens_single + est_tokens_loop
    writer_cost = settings.estimate_cost_usd(settings.gemini_model, int(total_tokens * 0.80))
    reviewer_cost = settings.estimate_cost_usd(settings.reviewer_model or settings.gemini_model, int(total_tokens * 0.20))
    return {
        "briefs": num_briefs,
        "total_runs": num_briefs * 2,
        "estimated_total_tokens": total_tokens,
        "estimated_cost_usd": round(writer_cost + reviewer_cost, 4),
        "writer_model": settings.gemini_model,
        "reviewer_model": settings.reviewer_model or settings.gemini_model,
    }


def _mean_std(values: list[float]) -> tuple[float, float]:
    if not values:
        return 0.0, 0.0
    if len(values) == 1:
        return round(values[0], 4), 0.0
    return round(statistics.mean(values), 4), round(statistics.stdev(values), 4)


def build_summary_markdown(rows: list[dict[str, Any]], *, mode_label: str, timestamp: str) -> str:
    """Build a Markdown summary comparing (a) single_pass vs (b) full_loop with mean +/- std."""
    single_rows = [r for r in rows if r["config"] == "single_pass"]
    loop_rows = [r for r in rows if r["config"] == "full_loop"]

    metrics_spec = [
        ("Reviewer Score (/10)", "reviewer_score", ".2f"),
        ("Voice-Match Score (/10)", "voice_match_score", ".2f"),
        ("Verified Traceable Ratio", "verified_traceable_ratio", ".2%"),
        ("Revisions Used", "revisions_used", ".2f"),
        ("Tokens / Run", "tokens", ".1f"),
        ("Cost / Run (USD)", "cost_usd", ".5f"),
        ("Latency (s)", "latency_s", ".3f"),
    ]

    banner = (
        f"# Evaluation Summary — {mode_label} ({timestamp})\n\n"
        if mode_label == "LIVE_GEMINI"
        else f"# MOCK Evaluation Summary — Offline Demo Mode ({timestamp})\n\n"
        "> **MOCK NOTICE:** Executed in `--mode demo` using deterministic mock outputs (`MOCK`). "
        "These numbers do NOT reflect live LLM quality or API cost and are excluded from the main live results table.\n\n"
    )

    lines = [
        banner,
        f"- **Briefs evaluated:** {len(single_rows)}",
        f"- **Mode:** `{mode_label}`",
        "",
        "| Metric | (a) Single Pass (Mean ± Std) | (b) Full Loop (Mean ± Std) | Delta (b - a) |",
        "| --- | :---: | :---: | :---: |",
    ]
    for label, key, fmt in metrics_spec:
        s_vals = [float(r[key]) for r in single_rows]
        l_vals = [float(r[key]) for r in loop_rows]
        s_m, s_sd = _mean_std(s_vals)
        l_m, l_sd = _mean_std(l_vals)
        delta = l_m - s_m
        sign = "+" if delta >= 0 else ""
        if fmt.endswith("%"):
            s_str = f"{s_m:.1%} ± {s_sd:.1%}"
            l_str = f"{l_m:.1%} ± {l_sd:.1%}"
            d_str = f"{sign}{delta:.1%}"
        else:
            s_str = f"{format(s_m, fmt)} ± {format(s_sd, fmt)}"
            l_str = f"{format(l_m, fmt)} ± {format(l_sd, fmt)}"
            d_str = f"{sign}{format(delta, fmt)}"
        lines.append(f"| {label} | {s_str} | {l_str} | {d_str} |")

    return "\n".join(lines) + "\n"


def run_eval_suite(
    *,
    mode: str = "demo",
    briefs_path: Path = DEFAULT_BRIEFS_PATH,
    results_dir: Path = RESULTS_DIR,
    limit: int | None = None,
    write_main_table: bool = False,
) -> tuple[Path, Path, list[dict[str, Any]]]:
    """Run (a) single_pass and (b) full_loop across briefs and write CSV + Markdown summary."""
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

    ensure_seed_profiles()
    briefs = load_briefs(briefs_path, limit=limit)
    results_dir.mkdir(parents=True, exist_ok=True)
    mode_label = "MOCK" if normalized_mode == "demo" else "LIVE_GEMINI"
    rows: list[dict[str, Any]] = []

    configs = [
        ("single_pass", 0),
        ("full_loop", 3),
    ]

    for item in briefs:
        pack_id: PackId = item["pack_id"]
        profile_id = item["profile_id"]
        for config_name, max_rev in configs:
            run_settings = StudioSettings(
                gemini_api_key="" if normalized_mode == "demo" else base_settings.gemini_api_key,
                gemini_model=base_settings.gemini_model,
                gemini_pro_model=base_settings.gemini_pro_model,
                reviewer_model=base_settings.reviewer_model,
                llm_provider="mock" if normalized_mode == "demo" else "gemini",
                demo_mode=(normalized_mode == "demo"),
                max_revision_rounds=max_rev,
                review_pass_threshold=8,
                token_budget=base_settings.token_budget,
            )
            t0 = time.perf_counter()
            out = run_core_ideation(
                brief=item["brief"],
                pack_id=pack_id,
                profile_id=profile_id,
                settings=run_settings,
                require_human_checkpoints=False,
            )
            elapsed = round(time.perf_counter() - t0, 4)
            reviewer = out.get("reviewer_result") or {}
            rubric = reviewer.get("rubric") or {}
            fact_report = out.get("fact_check_report") or {}
            telemetry = out.get("agent_telemetry") or []
            total_cost = round(sum(float(t.get("estimated_cost_usd", 0.0)) for t in telemetry), 6)

            rows.append(
                {
                    "brief_id": item["brief_id"],
                    "pack_id": pack_id,
                    "profile_id": profile_id,
                    "language": item.get("language", "English"),
                    "config": config_name,
                    "mode": mode_label,
                    "reviewer_score": int(reviewer.get("score", 0)),
                    "voice_match_score": int(rubric.get("tone_match", 0)),
                    "verified_traceable_ratio": float(fact_report.get("traceable_fact_ratio", 0.0)),
                    "revisions_used": len(out.get("score_history") or []),
                    "tokens": int(out.get("tokens_used", 0)),
                    "cost_usd": total_cost,
                    "latency_s": elapsed,
                }
            )

    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    prefix = "MOCK_" if normalized_mode == "demo" else "live_"
    csv_path = results_dir / f"{prefix}{ts}.csv"
    md_path = results_dir / f"{prefix}{ts}_summary.md"

    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    summary_md = build_summary_markdown(rows, mode_label=mode_label, timestamp=ts)
    md_path.write_text(summary_md, encoding="utf-8")

    if normalized_mode == "live" and write_main_table:
        with MAIN_LIVE_RESULTS_CSV.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        MAIN_LIVE_SUMMARY_MD.write_text(summary_md, encoding="utf-8")

    return csv_path, md_path, rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Multi-Agent Content Studio evaluation harness.")
    parser.add_argument("--mode", choices=["demo", "live"], default="demo", help="Execution mode (default: demo).")
    parser.add_argument("--briefs", type=Path, default=DEFAULT_BRIEFS_PATH, help="Path to briefs.jsonl.")
    parser.add_argument("--limit", type=int, default=None, help="Run only the first N briefs.")
    parser.add_argument(
        "--estimate-only",
        action="store_true",
        help="Print token and cost estimate for live mode without running.",
    )
    parser.add_argument(
        "--write-main",
        action="store_true",
        help="Update main live results table (only permitted in --mode live).",
    )
    args = parser.parse_args()

    briefs = load_briefs(args.briefs, limit=args.limit)
    if args.estimate_only:
        est = estimate_live_budget(len(briefs), StudioSettings())
        print(json.dumps(est, indent=2))
        return

    csv_path, md_path, rows = run_eval_suite(
        mode=args.mode,
        briefs_path=args.briefs,
        limit=args.limit,
        write_main_table=args.write_main,
    )
    print(f"Wrote {len(rows)} eval rows to {csv_path}")
    print(f"Wrote summary to {md_path}")
    print()
    print(md_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
