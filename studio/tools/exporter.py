"""Publisher formatter & bundle exporter (Markdown, WordPress HTML, JSON, Buffer CSV, ZIP)."""

from __future__ import annotations

import csv
import html
import io
import json
import zipfile
from pathlib import Path
from typing import Any

from studio.config import RUNS_DIR, ensure_data_dirs


def format_markdown_bundle(state: dict[str, Any]) -> str:
    """Render the complete approved content package as clean Markdown."""
    fact_report = state.get("fact_check_report") or {}
    draft = state.get("draft_content") or {}
    research = state.get("research_notes") or {}
    strategy = state.get("strategy_outline") or {}
    designer = state.get("designer_output") or {}
    reviewer = state.get("reviewer_result") or {}

    title = fact_report.get("edited_title") or draft.get("title") or "Untitled Content Package"
    body = fact_report.get("edited_body") or draft.get("body") or ""
    caption = fact_report.get("edited_caption") or draft.get("social_caption") or ""
    cta = fact_report.get("edited_cta") or draft.get("edited_cta") or draft.get("call_to_action") or ""

    lines = [
        f"# {title}",
        "",
        f"- **Run ID:** `{state.get('run_id', '')}`",
        f"- **Pack:** `{state.get('pack_id', '')}` | **Profile:** `{state.get('profile_id', '')}`",
        f"- **Reviewer Score:** {reviewer.get('score', 'N/A')}/10",
        f"- **Target Posting Time:** {strategy.get('recommended_posting_time', 'N/A')}",
        f"- **SEO Keywords:** {', '.join(strategy.get('seo_keywords', []))}",
        "",
        "---",
        "",
        body,
        "",
        "---",
        "",
        "## Social Caption",
        caption,
        "",
        "## Call to Action",
        cta,
        "",
        "## Visual Assets & Prompts",
    ]
    for asset in designer.get("assets", []):
        lines.append(f"- **{asset.get('purpose', 'Visual')}**: {asset.get('image_prompt', '')}")
        lines.append(f"  - *Layout:* {asset.get('layout_suggestion', '')}")

    lines.append("")
    lines.append("## Verified Research Sources")
    for fact in research.get("facts", []):
        lines.append(
            f"- `[{fact.get('fact_id', '')}]` {fact.get('claim', '')} — *{fact.get('source_title', '')}* ({fact.get('source_url', '')})"
        )
    return "\n".join(lines)


def format_wordpress_html(title: str, markdown_body: str, caption: str, cta: str) -> str:
    """Convert content package into clean WordPress-pasteable HTML."""
    paragraphs = []
    for block in markdown_body.split("\n\n"):
        stripped = block.strip()
        if not stripped:
            continue
        if stripped.startswith("### "):
            paragraphs.append(f"<h3>{html.escape(stripped[4:])}</h3>")
        elif stripped.startswith("## "):
            paragraphs.append(f"<h2>{html.escape(stripped[3:])}</h2>")
        elif stripped.startswith("# "):
            paragraphs.append(f"<h1>{html.escape(stripped[2:])}</h1>")
        else:
            paragraphs.append(f"<p>{html.escape(stripped).replace(chr(10), '<br/>')}</p>")

    return "\n".join(
        [
            f"<article>",
            f"  <h1>{html.escape(title)}</h1>",
            *[f"  {p}" for p in paragraphs],
            f"  <hr/>",
            f"  <p><strong>Social Caption:</strong> {html.escape(caption)}</p>",
            f"  <p><strong>CTA:</strong> {html.escape(cta)}</p>",
            f"</article>",
        ]
    )


def export_package_bundle(
    state: dict[str, Any],
    extensions_data: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Write all outputs into `data/runs/<run_id>/` and create a ZIP archive.

    Returns `(export_dir, zip_path)`.
    """
    ensure_data_dirs()
    run_id = state.get("run_id") or "latest_run"
    export_dir = RUNS_DIR / run_id
    export_dir.mkdir(parents=True, exist_ok=True)

    md_bundle = format_markdown_bundle(state)
    fact_report = state.get("fact_check_report") or {}
    draft = state.get("draft_content") or {}
    title = fact_report.get("edited_title") or draft.get("title") or "Untitled"
    body = fact_report.get("edited_body") or draft.get("body") or ""
    caption = fact_report.get("edited_caption") or draft.get("social_caption") or ""
    cta = fact_report.get("edited_cta") or draft.get("call_to_action") or ""
    wp_html = format_wordpress_html(title, body, caption, cta)

    (export_dir / "package.md").write_text(md_bundle, encoding="utf-8")
    (export_dir / "wordpress.html").write_text(wp_html, encoding="utf-8")
    (export_dir / "state.json").write_text(
        json.dumps({"core": state, "extensions": extensions_data or {}}, indent=2),
        encoding="utf-8",
    )

    # Export Buffer-compatible CSV if scheduler slots exist
    sched = (extensions_data or {}).get("scheduler") or {}
    if sched.get("slots"):
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["Platform", "Title", "RecommendedDatetime", "Status", "Rationale"])
        for slot in sched["slots"]:
            writer.writerow(
                [
                    slot.get("platform", ""),
                    slot.get("title", ""),
                    slot.get("recommended_datetime", ""),
                    slot.get("status", "sandbox"),
                    slot.get("rationale", ""),
                ]
            )
        (export_dir / "buffer_schedule.csv").write_text(buf.getvalue(), encoding="utf-8")

    # Export SRT files if localization exists
    loc = (extensions_data or {}).get("localization") or {}
    for variant in loc.get("variants", []):
        if variant.get("srt_subtitles"):
            lang_slug = variant.get("language", "lang").lower().replace(" ", "_").replace("(", "").replace(")", "")
            (export_dir / f"subtitles_{lang_slug}.srt").write_text(
                variant["srt_subtitles"], encoding="utf-8"
            )

    zip_path = export_dir / f"{run_id}_package.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for file in export_dir.iterdir():
            if file.is_file() and file != zip_path:
                zf.write(file, arcname=file.name)

    return str(export_dir), str(zip_path)
