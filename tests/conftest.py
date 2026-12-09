"""Shared offline test fixtures isolating runtime data, runs, metrics, and audit logs from repo `data/`."""

from __future__ import annotations

import pytest

import studio.agents.core as studio_agents_core
import studio.config as studio_config
import studio.ea.exporter as studio_ea_exporter
import studio.metrics as studio_metrics
import studio.rag.store as studio_rag_store
import studio.tools.exporter as studio_tools_exporter

REAL_BASE_DIR = studio_config.BASE_DIR
REAL_DATA_DIR = studio_config.BASE_DIR / "data"
REAL_RUNS_DIR = REAL_DATA_DIR / "runs"


@pytest.fixture(autouse=True, scope="session")
def _isolate_runtime_paths(tmp_path_factory: pytest.TempPathFactory):
    """Redirect DATA_DIR, RUNS_DIR, PROFILES_DIR, METRICS_FILE, AUDIT_LOG_FILE, and RUNS_LOG_FILE to tmp."""
    tmp_root = tmp_path_factory.mktemp("isolated_studio_runtime")
    tmp_data = tmp_root / "data"
    tmp_profiles = tmp_data / "profiles"
    tmp_runs = tmp_data / "runs"
    tmp_logs = tmp_root / "logs"
    tmp_metrics = tmp_data / "metrics_history.json"
    tmp_audit = tmp_data / "audit_log.jsonl"
    tmp_runs_log = tmp_logs / "runs.jsonl"
    for p in (tmp_data, tmp_profiles, tmp_runs, tmp_logs):
        p.mkdir(parents=True, exist_ok=True)

    saved = {
        "cfg_data": studio_config.DATA_DIR,
        "cfg_profiles": studio_config.PROFILES_DIR,
        "cfg_runs": studio_config.RUNS_DIR,
        "cfg_metrics": studio_config.METRICS_FILE,
        "cfg_audit": studio_config.AUDIT_LOG_FILE,
        "cfg_logs": studio_config.LOGS_DIR,
        "cfg_runs_log": studio_config.RUNS_LOG_FILE,
        "mod_metrics": studio_metrics.METRICS_FILE,
        "mod_audit": studio_metrics.AUDIT_LOG_FILE,
        "mod_runs_log": studio_metrics.RUNS_LOG_FILE,
        "core_runs": studio_agents_core.RUNS_DIR,
        "ea_runs": studio_ea_exporter.RUNS_DIR,
        "tools_runs": studio_tools_exporter.RUNS_DIR,
        "rag_profiles": studio_rag_store.PROFILES_DIR,
    }

    studio_config.DATA_DIR = tmp_data
    studio_config.PROFILES_DIR = tmp_profiles
    studio_config.RUNS_DIR = tmp_runs
    studio_config.METRICS_FILE = tmp_metrics
    studio_config.AUDIT_LOG_FILE = tmp_audit
    studio_config.LOGS_DIR = tmp_logs
    studio_config.RUNS_LOG_FILE = tmp_runs_log

    studio_metrics.METRICS_FILE = tmp_metrics
    studio_metrics.AUDIT_LOG_FILE = tmp_audit
    studio_metrics.RUNS_LOG_FILE = tmp_runs_log

    studio_agents_core.RUNS_DIR = tmp_runs
    studio_ea_exporter.RUNS_DIR = tmp_runs
    studio_tools_exporter.RUNS_DIR = tmp_runs
    studio_rag_store.PROFILES_DIR = tmp_profiles

    try:
        yield tmp_root
    finally:
        studio_config.DATA_DIR = saved["cfg_data"]
        studio_config.PROFILES_DIR = saved["cfg_profiles"]
        studio_config.RUNS_DIR = saved["cfg_runs"]
        studio_config.METRICS_FILE = saved["cfg_metrics"]
        studio_config.AUDIT_LOG_FILE = saved["cfg_audit"]
        studio_config.LOGS_DIR = saved["cfg_logs"]
        studio_config.RUNS_LOG_FILE = saved["cfg_runs_log"]

        studio_metrics.METRICS_FILE = saved["mod_metrics"]
        studio_metrics.AUDIT_LOG_FILE = saved["mod_audit"]
        studio_metrics.RUNS_LOG_FILE = saved["mod_runs_log"]

        studio_agents_core.RUNS_DIR = saved["core_runs"]
        studio_ea_exporter.RUNS_DIR = saved["ea_runs"]
        studio_tools_exporter.RUNS_DIR = saved["tools_runs"]
        studio_rag_store.PROFILES_DIR = saved["rag_profiles"]


@pytest.fixture(autouse=True)
def _guard_real_runs_dir():
    """Fail immediately if any test writes or deletes entries in the repo's real data/runs directory."""
    before = set(p.name for p in REAL_RUNS_DIR.iterdir()) if REAL_RUNS_DIR.exists() else set()
    yield
    after = set(p.name for p in REAL_RUNS_DIR.iterdir()) if REAL_RUNS_DIR.exists() else set()
    diff = before.symmetric_difference(after)
    assert not diff, f"Test touched real data/runs directory! Changed entries: {sorted(diff)}"
