"""Persistent metrics and audit log utilities (PDF 1 Section 9 & PDF 3 compliance)."""

from __future__ import annotations

import json
from typing import Any

from studio.config import AUDIT_LOG_FILE, METRICS_FILE, RUNS_LOG_FILE, ensure_data_dirs
from studio.schemas import AuditEntry, RunMetric


def load_metrics() -> list[RunMetric]:
    """Load historical run metrics from disk."""
    ensure_data_dirs()
    if not METRICS_FILE.exists():
        return []
    raw = json.loads(METRICS_FILE.read_text(encoding="utf-8"))
    return [RunMetric.model_validate(item) for item in raw]


def filter_real_metrics(metrics: list[RunMetric]) -> list[RunMetric]:
    """Return only non-MOCK live metrics, excluding demo and MOCK runs."""
    return [m for m in metrics if not m.is_mock and m.mode not in {"demo", "MOCK"}]


def load_real_metrics() -> list[RunMetric]:
    """Load only non-MOCK live run metrics from disk."""
    return filter_real_metrics(load_metrics())


def record_run_metric(metric: RunMetric) -> None:
    """Append or update a run metric in persistent history."""
    metrics = load_metrics()
    updated = [m for m in metrics if m.run_id != metric.run_id]
    updated.append(metric)
    METRICS_FILE.write_text(
        json.dumps([m.model_dump() for m in updated], indent=2),
        encoding="utf-8",
    )


def update_human_feedback(run_id: str, rating: int, approved: bool) -> bool:
    """Update human 1-5 rating and approval status for a completed run."""
    metrics = load_metrics()
    found = False
    for m in metrics:
        if m.run_id == run_id:
            m.human_rating = rating
            m.human_approved = approved
            found = True
    if found:
        METRICS_FILE.write_text(
            json.dumps([m.model_dump() for m in metrics], indent=2),
            encoding="utf-8",
        )
    return found


def append_audit_entry(entry: AuditEntry) -> None:
    """Append an immutable audit log entry as JSONL."""
    ensure_data_dirs()
    with AUDIT_LOG_FILE.open("a", encoding="utf-8") as fh:
        fh.write(entry.model_dump_json() + "\n")


def load_audit_log(limit: int = 100) -> list[AuditEntry]:
    """Load most recent audit log entries."""
    ensure_data_dirs()
    if not AUDIT_LOG_FILE.exists():
        return []
    lines = [ln.strip() for ln in AUDIT_LOG_FILE.read_text(encoding="utf-8").splitlines() if ln.strip()]
    entries = [AuditEntry.model_validate_json(ln) for ln in lines[-limit:]]
    return list(reversed(entries))


def append_run_log(record: dict[str, Any]) -> None:
    """Append a structured run observability record to `logs/runs.jsonl`."""
    ensure_data_dirs()
    with RUNS_LOG_FILE.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")


def load_runs_log(limit: int = 50) -> list[dict[str, Any]]:
    """Load most recent structured run logs from `logs/runs.jsonl`."""
    ensure_data_dirs()
    if not RUNS_LOG_FILE.exists():
        return []
    lines = [ln.strip() for ln in RUNS_LOG_FILE.read_text(encoding="utf-8").splitlines() if ln.strip()]
    return [json.loads(ln) for ln in reversed(lines[-limit:])]
