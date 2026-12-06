"""Evaluation harness comparing (a) single-pass vs. (b) full review loop with blind rating export."""

from __future__ import annotations

import argparse
import csv
import json
import random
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
BLIND_SHEET_PATH = ROOT_DIR / "evals" / "rating_sheet.md"
BLIND_KEY_PATH = ROOT_DIR / "evals" / "rating_key.json"

CSV_FIELDS = [
    "brief_id",
    "pack_id",
    "profile_id",
    "language",
    "config",
    "mode",
    "writer_model",
    "reviewer_model",
    "embed_model",
    "sdk_version",
    "run_date_utc",
    "max_output_tokens",
    "thinking_level",
    "reviewer_score",
    "voice_match_score",
    "verified_traceable_ratio",
    "web_search_enabled",
    "grounding_dropped",
    "revisions_used",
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
    briefs_path: Path,
    limit: int | None = None,
    brief_ids: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Load evaluation briefs from JSONL, optionally filtered by IDs or truncated to `limit`."""
    lines = [ln.strip() for ln in briefs_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    briefs = [json.loads(ln) for ln in lines]
    if brief_ids:
        wanted = set(brief_ids)
        briefs = [b for b in briefs if b.get("brief_id") in wanted]
    if limit is not None and limit > 0:
        return briefs[:limit]
    return briefs


def estimate_live_budget(num_briefs: int, settings: StudioSettings) -> dict[str, Any]:
    """Estimate expected AND worst-case tokens and USD cost (output cap incl. thinking)."""
    writer_model = settings.gemini_model
    reviewer_model = settings.reviewer_model or settings.gemini_model
    out_cap = max(256, int(settings.max_output_tokens))

    # Calls per brief: single_pass = 6 writer/core + 1 reviewer; full_loop (3 rounds max) = 10 + 3
    exp_writer_calls = num_briefs * (6 + 8)  # assume ~2 rounds avg in full_loop
    exp_rev_calls = num_briefs * (1 + 2)
    exp_in_per_call = 1800
    exp_out_per_call = min(out_cap, 900)

    exp_w_in = exp_writer_calls * exp_in_per_call
    exp_w_out = exp_writer_calls * exp_out_per_call
    exp_r_in = exp_rev_calls * exp_in_per_call
    exp_r_out = exp_rev_calls * exp_out_per_call
    exp_cost = settings.estimate_cost_usd(
        writer_model, exp_w_in + exp_w_out, input_tokens=exp_w_in, output_tokens=exp_w_out
    ) + settings.estimate_cost_usd(
        reviewer_model, exp_r_in + exp_r_out, input_tokens=exp_r_in, output_tokens=exp_r_out
    )

    # Worst-case: full_loop hits all max_revision_rounds (3) and every call hits max_output_tokens (incl. thinking)
    max_rounds = max(1, int(settings.max_revision_rounds))
    wc_writer_calls = num_briefs * (6 + (4 + max_rounds * 2))
    wc_rev_calls = num_briefs * (1 + max_rounds)
    wc_in_per_call = 2500
    wc_out_per_call = out_cap

    wc_w_in = wc_writer_calls * wc_in_per_call
    wc_w_out = wc_writer_calls * wc_out_per_call
    wc_r_in = wc_rev_calls * wc_in_per_call
    wc_r_out = wc_rev_calls * wc_out_per_call
    wc_cost = settings.estimate_cost_usd(
        writer_model, wc_w_in + wc_w_out, input_tokens=wc_w_in, output_tokens=wc_w_out
    ) + settings.estimate_cost_usd(
        reviewer_model, wc_r_in + wc_r_out, input_tokens=wc_r_in, output_tokens=wc_r_out
    )

    return {
        "briefs": num_briefs,
        "total_runs": num_briefs * 2,
        "writer_model": writer_model,
        "reviewer_model": reviewer_model,
        "embed_model": settings.gemini_embed_model,
        "max_output_tokens_cap": out_cap,
        "thinking_level": settings.thinking_level,
        "model_pricing_per_1m_tokens": {
            writer_model: settings.model_pricing_per_1m_tokens.get(writer_model),
            reviewer_model: settings.model_pricing_per_1m_tokens.get(reviewer_model),
        },
        "expected": {
            "llm_calls": exp_writer_calls + exp_rev_calls,
            "input_tokens": exp_w_in + exp_r_in,
            "output_plus_thinking_tokens": exp_w_out + exp_r_out,
            "total_tokens": exp_w_in + exp_w_out + exp_r_in + exp_r_out,
            "estimated_cost_usd": round(exp_cost, 4),
        },
        "worst_case": {
            "llm_calls": wc_writer_calls + wc_rev_calls,
            "input_tokens": wc_w_in + wc_r_in,
            "output_plus_thinking_tokens": wc_w_out + wc_r_out,
            "total_tokens": wc_w_in + wc_w_out + wc_r_in + wc_r_out,
            "estimated_cost_usd": round(wc_cost, 4),
        },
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
    """Build a Markdown summary comparing (a) single_pass vs (b) full_loop with mean +/- std."""
    single_rows = [r for r in rows if r["config"] == "single_pass"]
    loop_rows = [r for r in rows if r["config"] == "full_loop"]
    meta = metadata or {}

    metrics_spec = [
        ("Reviewer Score (/10)", "reviewer_score", ".2f"),
        ("Voice-Match Score (/10)", "voice_match_score", ".2f"),
        ("Verified Traceable Ratio", "verified_traceable_ratio", ".2%"),
        ("Revisions Used", "revisions_used", ".2f"),
        ("Tokens / Run", "tokens", ".1f"),
        ("Cost / Run (USD)", "cost_usd", ".5f"),
        ("Latency (s)", "latency_s", ".3f"),
    ]

    web_search_enabled = bool(meta.get("web_search_enabled", True))
    if mode_label == "LIVE":
        title_mode = (
            "LIVE · web search/grounding DISABLED"
            if not web_search_enabled
            else "LIVE"
        )
        banner = f"# {title_mode} — Evaluation Summary ({timestamp})\n\n"
    else:
        banner = (
            f"# MOCK Evaluation Summary — Offline Demo Mode ({timestamp})\n\n"
            "> **MOCK NOTICE:** Executed in `--mode demo` using deterministic mock outputs (`MOCK`). "
            "These numbers do NOT reflect live LLM quality or API cost and are excluded from the main live results table.\n\n"
        )

    lines = [
        banner,
        f"- **Briefs evaluated:** `n={len(single_rows) or len(loop_rows)}`",
        f"- **Mode:** `{mode_label}{' · web search/grounding DISABLED' if (mode_label == 'LIVE' and not web_search_enabled) else ''}`",
        f"- **Writer Model:** `{meta.get('writer_model', 'unknown')}` | **Reviewer Model:** `{meta.get('reviewer_model', 'unknown')}`",
        f"- **Embed Model:** `{meta.get('embed_model', 'unknown')}` | **google-genai SDK:** `{meta.get('sdk_version', 'unknown')}`",
        f"- **Date (UTC):** `{meta.get('run_date_utc', timestamp)}` | **Output Cap:** `{meta.get('max_output_tokens', '')}` | **Thinking:** `{meta.get('thinking_level', '')}`",
        f"- **Web Search / Grounding:** `web_search_enabled={'true' if web_search_enabled else 'false'}` | **Grounding Dropped Count:** {sum(1 for r in rows if r.get('grounding_dropped'))} / {len(rows)} runs",
    ]
    if not web_search_enabled:
        lines.extend(
            [
                "",
                "> **Scope Note (Web Search Disabled):** Google Search grounding was intentionally disabled (`web_search_enabled=false`, tracked separately from `grounding_dropped`). "
                "With no web sources, `verified_traceable_ratio` covers onboarding and RAG facts only and must not be presented as web verification.",
            ]
        )
    lines.extend(
        [
            "",
            "| Metric | (a) Single Pass (Mean ± Std) | (b) Full Loop (Mean ± Std) | Delta (b - a) |",
            "| --- | :---: | :---: | :---: |",
        ]
    )
    for label, key, fmt in metrics_spec:
        s_vals = [float(r[key]) for r in single_rows]
        l_vals = [float(r[key]) for r in loop_rows]
        s_m, s_sd = _mean_std(s_vals)
        l_m, l_sd = _mean_std(l_vals)
        delta = l_m - s_m
        sign = "+" if delta >= 0 else ""
        if not single_rows:
            s_str = "n/a"
        elif fmt.endswith("%"):
            s_str = f"{s_m:.1%} ± {s_sd:.1%}"
        else:
            s_str = f"{format(s_m, fmt)} ± {format(s_sd, fmt)}"
        if not loop_rows:
            l_str = "n/a"
        elif fmt.endswith("%"):
            l_str = f"{l_m:.1%} ± {l_sd:.1%}"
        else:
            l_str = f"{format(l_m, fmt)} ± {format(l_sd, fmt)}"
        if not single_rows or not loop_rows:
            d_str = "n/a"
        elif fmt.endswith("%"):
            d_str = f"{sign}{delta:.1%}"
        else:
            d_str = f"{sign}{format(delta, fmt)}"
        lines.append(f"| {label} | {s_str} | {l_str} | {d_str} |")

    return "\n".join(lines) + "\n"


def generate_blind_rating_sheet(
    artifacts: list[dict[str, Any]],
    *,
    sheet_path: Path = BLIND_SHEET_PATH,
    key_path: Path = BLIND_KEY_PATH,
    seed: int | None = None,
    header_label: str | None = None,
) -> tuple[Path, Path]:
    """Write randomized blind outputs (no scores/verifier/config hints) and separate rating key."""
    rng = random.Random(seed)
    shuffled = list(artifacts)
    rng.shuffle(shuffled)

    sheet_title = (
        f"# Blind Human Rating Sheet ({header_label})"
        if header_label
        else "# Blind Human Rating Sheet"
    )
    sheet_lines = [
        sheet_title,
        "",
        "Rate each sample independently in `evals/human_ratings.csv` (or map Sample ID after rating via `evals/rating_key.json`).",
        "No reviewer scores, verifier results, or configuration hints are shown here.",
        "",
    ]
    key_records: list[dict[str, Any]] = []

    for idx, item in enumerate(shuffled, start=1):
        sample_label = f"Sample {chr(64 + idx) if idx <= 26 else idx}"
        sheet_lines.extend(
            [
                "---",
                f"## {sample_label}",
                f"**Pack:** `{item['pack_id']}` | **Language:** `{item['language']}`",
                "",
                f"### {item['edited_title']}",
                "",
                item["edited_body"],
                "",
                f"**Social Caption:** {item['edited_caption']}",
                "",
                f"**Call to Action:** {item['edited_cta']}",
                "",
                "### Cited Sources",
            ]
        )
        facts = item.get("facts") or []
        if facts:
            for f in facts:
                sheet_lines.append(
                    f"- `[{f.get('fact_id', '')}]` {f.get('claim', '')} — *{f.get('source_title', '')}* ({f.get('source_url', '')})"
                )
        else:
            sheet_lines.append("- *(No sources listed)*")
        sheet_lines.append("")

        key_records.append(
            {
                "sample_id": sample_label,
                "brief_id": item["brief_id"],
                "pack_id": item["pack_id"],
                "language": item["language"],
                "config": item["config"],
                "mode": item["mode"],
                "reviewer_score": item["reviewer_score"],
                "verified_traceable_ratio": item["verified_traceable_ratio"],
                "web_search_enabled": item.get("web_search_enabled", "true"),
                "grounding_dropped": item["grounding_dropped"],
                "revisions_used": item["revisions_used"],
                "tokens": item["tokens"],
                "cost_usd": item["cost_usd"],
                "latency_s": item["latency_s"],
            }
        )

    sheet_path.write_text("\n".join(sheet_lines), encoding="utf-8")
    key_path.write_text(json.dumps(key_records, indent=2), encoding="utf-8")
    return sheet_path, key_path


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
    max_hydrogen_calls: int = 18,
    web_search_enabled: bool = True,
    configs_to_run: list[str] | None = None,
    resume: bool = False,
    checkpoint_path: Path | None = None,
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
    briefs = load_briefs(briefs_path, limit=limit, brief_ids=brief_ids)
    results_dir.mkdir(parents=True, exist_ok=True)
    mode_label = "MOCK" if normalized_mode == "demo" else "LIVE"
    sdk_version = _get_genai_sdk_version()
    run_date_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    writer_model = "mock" if normalized_mode == "demo" else base_settings.gemini_model
    reviewer_model = "mock" if normalized_mode == "demo" else (base_settings.reviewer_model or base_settings.gemini_model)
    embed_model = "mock_tfidf" if normalized_mode == "demo" else base_settings.gemini_embed_model

    effective_pace = (
        pace_seconds
        if pace_seconds is not None
        else (6.5 if normalized_mode == "live" else 0.0)
    )
    cp_file = checkpoint_path or (results_dir / f"{mode_label}_checkpoint.json")

    rows: list[dict[str, Any]] = []
    blind_artifacts: list[dict[str, Any]] = []
    completed_keys: set[tuple[str, str]] = set()
    hydrogen_calls_used = 0
    if resume and cp_file.exists():
        cp_data = json.loads(cp_file.read_text(encoding="utf-8"))
        rows = list(cp_data.get("rows") or [])
        blind_artifacts = list(cp_data.get("blind_artifacts") or [])
        completed_keys = {(str(r["brief_id"]), str(r["config"])) for r in rows}
        hydrogen_calls_used = int(cp_data.get("hydrogen_calls_used", 0))

    all_configs = [("single_pass", 0), ("full_loop", 3)]
    if configs_to_run:
        allowed = {c.strip() for c in configs_to_run if c.strip()}
        configs = [c for c in all_configs if c[0] in allowed]
        if not configs:
            raise ValueError(f"Unsupported configs {configs_to_run}; expected 'single_pass' and/or 'full_loop'.")
    else:
        configs = all_configs

    hydrogen_models = {m for m in (base_settings.reviewer_model, base_settings.gemini_pro_model) if m}
    csv_path = results_dir / f"{mode_label}_empty.csv"
    md_path = results_dir / f"{mode_label}_empty_summary.md"

    try:
        for item in briefs:
            pack_id: PackId = item["pack_id"]
            profile_id = item["profile_id"]
            for config_name, max_rev in configs:
                if (item["brief_id"], config_name) in completed_keys:
                    continue

                if normalized_mode == "live" and max_hydrogen_calls > 0:
                    planned_hydrogen = 1 if config_name == "single_pass" else min(3, max_hydrogen_calls)
                    if hydrogen_calls_used >= max_hydrogen_calls or (
                        hydrogen_calls_used + planned_hydrogen > max_hydrogen_calls
                    ):
                        raise RuntimeError(
                            f"Stopped before {item['brief_id']} ({config_name}) to stay within daily Hydrogen cap "
                            f"({hydrogen_calls_used}/{max_hydrogen_calls} calls used). Resume after daily reset with --resume."
                        )

                run_settings = StudioSettings(
                    gemini_api_key="" if normalized_mode == "demo" else base_settings.gemini_api_key,
                    gemini_model=base_settings.gemini_model,
                    gemini_pro_model=base_settings.gemini_pro_model,
                    reviewer_model=base_settings.reviewer_model,
                    gemini_embed_model=base_settings.gemini_embed_model,
                    llm_provider="mock" if normalized_mode == "demo" else "gemini",
                    demo_mode=(normalized_mode == "demo"),
                    enable_web_search=web_search_enabled,
                    max_output_tokens=base_settings.max_output_tokens,
                    thinking_level=base_settings.thinking_level,
                    llm_max_retries=4 if normalized_mode == "live" else base_settings.llm_max_retries,
                    llm_retry_base_delay=15.0 if normalized_mode == "live" else base_settings.llm_retry_base_delay,
                    call_pace_seconds=effective_pace,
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
                research = out.get("research_notes") or {}
                telemetry = out.get("agent_telemetry") or []
                total_cost = round(sum(float(t.get("estimated_cost_usd", 0.0)) for t in telemetry), 6)
                grounding_dropped = bool(out.get("grounding_dropped", False))

                row = {
                    "brief_id": item["brief_id"],
                    "pack_id": pack_id,
                    "profile_id": profile_id,
                    "language": item.get("language", "English"),
                    "config": config_name,
                    "mode": mode_label,
                    "writer_model": writer_model,
                    "reviewer_model": reviewer_model,
                    "embed_model": embed_model,
                    "sdk_version": sdk_version,
                    "run_date_utc": run_date_utc,
                    "max_output_tokens": run_settings.max_output_tokens,
                    "thinking_level": run_settings.thinking_level,
                    "reviewer_score": int(reviewer.get("score", 0)),
                    "voice_match_score": int(rubric.get("tone_match", 0)),
                    "verified_traceable_ratio": float(fact_report.get("traceable_fact_ratio", 0.0)),
                    "web_search_enabled": "true" if web_search_enabled else "false",
                    "grounding_dropped": grounding_dropped,
                    "revisions_used": len(out.get("score_history") or []),
                    "tokens": int(out.get("tokens_used", 0)),
                    "cost_usd": total_cost,
                    "latency_s": elapsed,
                }
                run_hydrogen_calls = sum(
                    1 + int(t.get("retries", 0))
                    for t in telemetry
                    if str(t.get("model", "")) in hydrogen_models
                )
                hydrogen_calls_used += run_hydrogen_calls
                rows.append(row)
                blind_artifacts.append(
                    {
                        **row,
                        "edited_title": fact_report.get("edited_title", ""),
                        "edited_body": fact_report.get("edited_body", ""),
                        "edited_caption": fact_report.get("edited_caption", ""),
                        "edited_cta": fact_report.get("edited_cta", ""),
                        "facts": research.get("facts", []),
                    }
                )
                completed_keys.add((item["brief_id"], config_name))
                cp_file.write_text(
                    json.dumps(
                        {
                            "rows": rows,
                            "blind_artifacts": blind_artifacts,
                            "hydrogen_calls_used": hydrogen_calls_used,
                        },
                        indent=2,
                    ),
                    encoding="utf-8",
                )

                running_cost = round(sum(float(r.get("cost_usd", 0.0)) for r in rows), 6)
                if normalized_mode == "live" and max_cost_usd > 0 and running_cost > max_cost_usd:
                    raise RuntimeError(
                        f"Stopped live evaluation: running cost ${running_cost:.4f} exceeded cap ${max_cost_usd:.2f}."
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
                    "writer_model": writer_model,
                    "reviewer_model": reviewer_model,
                    "embed_model": embed_model,
                    "sdk_version": sdk_version,
                    "run_date_utc": run_date_utc,
                    "max_output_tokens": base_settings.max_output_tokens,
                    "thinking_level": base_settings.thinking_level,
                    "web_search_enabled": web_search_enabled,
                },
            )
            md_path.write_text(summary_md, encoding="utf-8")
            if write_blind_sheet and blind_artifacts:
                sheet_label = (
                    "LIVE · web search/grounding DISABLED"
                    if (normalized_mode == "live" and not web_search_enabled)
                    else None
                )
                generate_blind_rating_sheet(
                    blind_artifacts,
                    sheet_path=blind_sheet_path,
                    key_path=blind_key_path,
                    header_label=sheet_label,
                )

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
    parser.add_argument("--brief-ids", type=str, default="", help="Comma-separated brief_ids to run.")
    parser.add_argument("--estimate-only", action="store_true", help="Print expected + worst-case estimate only.")
    parser.add_argument("--blind-sheet", action="store_true", help="Generate blind rating_sheet.md + rating_key.json.")
    parser.add_argument("--pace-seconds", type=float, default=None, help="Seconds to wait between live LLM calls.")
    parser.add_argument("--max-cost-usd", type=float, default=0.60, help="Abort live run if cost exceeds cap.")
    parser.add_argument("--max-hydrogen-calls", type=int, default=18, help="Daily cap on reviewer/Hydrogen calls including retries.")
    parser.add_argument("--no-web-search", action="store_true", help="Disable web search / Google Search grounding.")
    parser.add_argument("--configs", type=str, default="", help="Comma-separated configs to run (single_pass,full_loop).")
    parser.add_argument("--resume", action="store_true", help="Resume from saved checkpoint without repeating runs.")
    parser.add_argument("--write-main", action="store_true", help="Update main live table (only in --mode live).")
    args = parser.parse_args()

    ids = [b.strip() for b in args.brief_ids.split(",") if b.strip()] or None
    cfg_list = [c.strip() for c in args.configs.split(",") if c.strip()] or None
    briefs = load_briefs(args.briefs, limit=args.limit, brief_ids=ids)
    if args.estimate_only:
        est = estimate_live_budget(len(briefs), StudioSettings())
        print(json.dumps(est, indent=2))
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
        max_hydrogen_calls=args.max_hydrogen_calls,
        web_search_enabled=not args.no_web_search,
        configs_to_run=cfg_list,
        resume=args.resume,
    )
    print(f"Wrote {len(rows)} eval rows to {csv_path}")
    print(f"Wrote summary to {md_path}")
    print()
    print(md_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
