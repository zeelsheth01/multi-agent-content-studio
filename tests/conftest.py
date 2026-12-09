"""Shared offline test fixtures isolating runtime metrics/audit JSON from repo `data/`."""

from __future__ import annotations

import pytest

import studio.config as studio_config
import studio.metrics as studio_metrics


@pytest.fixture(autouse=True, scope="session")
def _isolate_metrics_and_audit_files(tmp_path_factory: pytest.TempPathFactory):
    """Avoid repeatedly reading/rewriting large host `data/metrics_history.json` during tests."""
    tmp_dir = tmp_path_factory.mktemp("telemetry_store")
    metrics_file = tmp_dir / "metrics_history.json"
    audit_file = tmp_dir / "audit_log.jsonl"

    orig_cfg_metrics = studio_config.METRICS_FILE
    orig_cfg_audit = studio_config.AUDIT_LOG_FILE
    orig_mod_metrics = studio_metrics.METRICS_FILE
    orig_mod_audit = studio_metrics.AUDIT_LOG_FILE

    studio_config.METRICS_FILE = metrics_file
    studio_config.AUDIT_LOG_FILE = audit_file
    studio_metrics.METRICS_FILE = metrics_file
    studio_metrics.AUDIT_LOG_FILE = audit_file
    try:
        yield
    finally:
        studio_config.METRICS_FILE = orig_cfg_metrics
        studio_config.AUDIT_LOG_FILE = orig_cfg_audit
        studio_metrics.METRICS_FILE = orig_mod_metrics
        studio_metrics.AUDIT_LOG_FILE = orig_mod_audit
