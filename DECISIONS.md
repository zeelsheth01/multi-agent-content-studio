# Architecture & Engineering Decisions

Concise rationale and trade-offs for key design choices in **Multi-Agent Content Studio**.

## 1. LangGraph vs. CrewAI
We chose **LangGraph** (`StateGraph`) over CrewAI because the core quality loop (`Writer -> Editor -> Reviewer -> Writer`) requires deterministic conditional routing, explicit state persistence (`StudioState`), and hard budget/round caps (`should_revise`). CrewAI accelerates role-playing prototypes, whereas LangGraph makes loop termination, human checkpoints, and per-node telemetry explicit and testable. *Trade-off:* slightly more boilerplate node wiring in exchange for predictable control flow.

## 2. Google Gemini (`google-genai`) Choice
We standardized on **Google Gemini** (`gemini-3.5-flash-lite` for drafting/research, `gemini-4-hydrogen` for `REVIEWER_MODEL`) behind an abstract `LLMProvider` interface (`studio/llm/client.py`). Gemini offers native Pydantic `response_schema` support, built-in Google Search grounding, embeddings (`gemini-embedding-001`), and strong Indic-language coverage (Hindi/Hinglish and Gujarati) in one SDK. *Trade-off:* some Gemini models reject combining `google_search` tools with `response_schema`, so `GeminiProvider` detects this, logs a warning, sets `grounding_dropped=True`, and surfaces it in the UI.

## 3. TF-IDF-First RAG + Optional Dense Embeddings
`ProfileRAGStore` (`studio/rag/store.py`) persists per-profile documents and builds a pure-Python TF-IDF cosine index by default, upgrading seamlessly to Gemini `gemini-embedding-001` when an API key is active. This avoids heavy native vector-DB build/binary failures on Python 3.13 while keeping client corpora strictly isolated per `profile_id` (essential for the Agency Pack). *Trade-off:* TF-IDF misses deep semantic synonyms offline, though it remains fast, deterministic, and zero-dependency.

## 4. Human-in-the-Loop Checkpoints
The workflow defaults to two human checkpoints: (1) approving a topic angle after `Manager` ideation, and (2) final sign-off before `Publisher` export / `Scheduler` sandbox promotion, with every approval written to `data/audit_log.jsonl`. Fully autonomous publishing risks off-brand opinions, unverified claims, or compliance violations (`#ad`, health/real-estate rules). *Trade-off:* adds two manual clicks per package in exchange for brand safety and auditability.

## 5. Bounded Revision Loop & Separate Reviewer Model
Self-correction is bounded by `MAX_REVISION_ROUNDS` (default `3`), `DEFAULT_TOKEN_BUDGET` (`120,000`), `MAX_OUTPUT_TOKENS` (`2048`), `THINKING_LEVEL` (`LOW`), and `REVIEWER_MODEL` (`gemini-4-hydrogen` — a different model version from the same vendor judging `gemini-3.5-flash-lite` drafts), while `writer_node` receives the Editor's previous edited draft rather than regenerating from scratch. *Trade-off:* same-vendor judging reduces single-model self-bias only partially compared to an independent vendor or human rater, and `full_loop` adds latency/cost when revisions trigger.

## 6. Explicit Offline Mock Mode
`MockDemoProvider` (`studio/llm/demo_responses.py`) returns deterministic mock JSON so CI, unit tests, and evaluators can exercise graph routing, URL/compliance checks, RAG retrieval, and exporters without API keys or network calls. All UI banners, `logs/runs.jsonl`, and `/evals` CSV/Markdown outputs tag demo runs `MOCK` and refuse writes to the live evaluation table. *Trade-off:* mock mode cannot measure real LLM prose quality—only live `--mode live` runs establish model performance.

## 7. Large Layer Output Limits
### Large layer output limits
To avoid `MAX_OUTPUT_TOKENS` truncation and respect Gemini free-tier RPM/RPD quotas across the 9-agent Enterprise Architect AI pipeline:
- **Per-agent output caps:** `orchestrator_node` enforces `ORCHESTRATOR_MAX_OUTPUT_TOKENS` (`1024`) and receives only the brief, active industry template, and delimited RAG reference notes rather than the full `ArchitectureModel`.
- **Small structured sub-calls for large layers (planned for Milestones 3–5):** The Application, Data, and Cloud/Infrastructure layers will each emit focused sub-schemas in separate bounded calls (e.g., Application landscape separate from Integrations; Data entities separate from the Mermaid `erDiagram`; Infrastructure nodes separate from the deployment diagram), keeping each structured JSON response compact under `MAX_OUTPUT_TOKENS=2048`.
- **Configurable pipeline scope & loop cap:** `PIPELINE_MODE` (`mvp` vs `full`) and `MAX_VALIDATION_ROUNDS=2` (default) cap total live requests so evaluation runs remain reproducible within free-tier daily budgets.
