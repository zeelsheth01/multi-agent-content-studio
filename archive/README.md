# Archive: Multi-Agent Content Studio Artifacts

**Pivot Date:** 2026-12-09
**Branch:** `enterprise-architecture`
**Preserved History:** The complete final state of **Multi-Agent Content Studio** remains intact on branch `main` and at local git tag `content-studio-v1`. Nothing was deleted during this pivot; all retired files were relocated using `git mv` to preserve full git history, with original contents and `MOCK` labels unchanged.

---

## Archived Folders

- **`archive/docs/`** — Original Content Studio specification PDFs (`1..3*.pdf`) and Content Studio Agent Console UI screenshots (`docs/screenshots/*.png`).
- **`archive/evals/`** — Legacy Content Studio evaluation datasets (`briefs.jsonl`, `golden_cases.jsonl`, `human_ratings.csv`) and `archive/evals/results/` containing Content Studio `MOCK_*` and partial `LIVE_*` evaluation/calibration runs.
- **`archive/tests/`** — Content-Studio-only tests (`test_workflow_core.py`, `test_fact_verification.py`, `test_packs_and_rag.py`, `test_evals.py`, `test_calibration.py`).
- **`archive/content_studio/`** — Destination reserved for Content-Studio-only runtime modules once the active Streamlit UI and EA exporter replace them cleanly.

---

## Pending Archive (Kept Until Replaced by EA UI / Exporter)

Because the existing Streamlit console (`app.py`, verified by `test_streamlit_app_renders_cleanly`) and shared engine helpers still import these modules, they remain in place temporarily and are scheduled for archiving/splitting as follows:

| File Path | Current Reason Kept | Scheduled Milestone |
| --- | --- | --- |
| `studio/agents/extensions.py` | Imported by `studio/ui/extensions_tabs.py` (reachable from `app.py`) and `tests/test_extensions_and_metrics.py` | Milestone 11 (EA UI) |
| `studio/ui/extensions_tabs.py` | Imported by `studio/ui/workspace.py` (`app.py`) | Milestone 11 (EA UI) |
| `studio/packs/__init__.py` | Package init for Content packs/profiles | Milestone 11 (EA UI) |
| `studio/packs/registry.py` | Imported by `app.py`, `studio/agents/core.py`, `studio/agents/extensions.py` | Milestone 11 (EA UI) |
| `studio/packs/profiles.py` | Imported by `app.py`, `studio/ui/*`, `studio/agents/*`, `evals/*` | Milestone 11 (EA UI) |
| `studio/tools/exporter.py` | Content WordPress/Buffer/SRT exporter imported by `studio/ui/workspace.py` and `studio/agents/core.py` | Milestone 6 / Milestone 11 |
| `studio/tools/web_search.py` | Content URL/citation verifier imported by `studio/agents/core.py` and `evals/calibrate_judge.py` | Milestone 11 (EA UI) |
| `studio/agents/core.py` | **Mixed:** holds shared `_append_log`/`_record_telemetry` used by `studio/ea/*`, plus Content agent nodes used by `app.py` & `tests/test_llm_client.py` | Milestone 11 (split helpers, archive Content nodes) |
| `studio/schemas.py` | **Mixed:** holds shared `AgentCallTelemetry`, `RunMetric`, `AuditEntry`, plus Content schemas imported by `app.py` | Milestone 11 (split shared metrics, archive Content schemas) |
| `studio/llm/demo_responses.py` | **Mixed:** holds both `ea_*` fixtures and Content fixtures imported by `studio/llm/client.py` | Milestone 11 (archive Content branches) |
| `studio/graph/workflow.py` | **Mixed:** holds both EA `StateGraph` and Content `run_core_*` entrypoints imported by `studio/ui/workspace.py` & `evals/run_evals.py` | Milestone 11 (archive Content workflow) |
| `tests/test_extensions_and_metrics.py` | Contains `test_streamlit_app_renders_cleanly` (`AppTest` smoke test for `app.py`) + Content extension test | Milestone 11 (replace with EA UI `AppTest`) |
| `tests/test_edge_cases_and_exporter.py` | **Mixed:** tests shared `GeminiProvider` retry & RAG ranking alongside Content BrandDeal & WordPress/SRT exporter | Milestone 11 (move shared tests, archive Content tests) |
| `tests/test_observability.py` | **Mixed:** tests shared `StudioSettings` cost math alongside Content `run_core_ideation` telemetry | Milestone 11 (migrate telemetry test to EA pipeline) |
