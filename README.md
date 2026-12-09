> **Migration Notice:** This branch is migrating from Multi-Agent Content Studio to Enterprise Architect AI. The final README comes in Milestone 11.

# Multi-Agent Content Studio

A modular **Multi-Agent Content Studio** built with **LangGraph**, **Google Gemini (`google-genai`)**, isolated per-profile **RAG**, deterministic URL citation checks, and **Streamlit**. One shared core engine powers **5 specialized Packs** (Creator, Small Business, Education, Real Estate, Agency) and **7 extension agents** with human-in-the-loop checkpoints, per-agent observability, and a bounded self-correcting review loop.

---

## Architecture

```mermaid
flowchart TD
    Brief["User Brief + Active Pack & Brand Profile"] --> Manager["Manager Agent (Orchestrator)"]
    Manager --> CP1{"Human Checkpoint 1<br/>(Approve Topic?)"}
    CP1 -->|Approved| Researcher["Researcher Agent<br/>(Web Search + Isolated RAG)"]
    Researcher --> Strategist["Strategist Agent<br/>(Angle, SEO, Outline, Timing)"]
    Strategist --> Writer["Writer Agent<br/>(Revises Prior Edited Draft + Facts)"]
    Writer --> Editor["Editor Agent<br/>(Deterministic URL Check + Polish)"]
    Editor --> Reviewer["Reviewer / Critic Agent<br/>(Separate REVIEWER_MODEL + Rubric)"]
    Reviewer -->|"Score < 8 & Within Rounds/Budget"| Writer
    Reviewer -->|"Score >= 8 or Guardrail Hit"| Designer["Designer Agent<br/>(Consistent Style Prompts / Gemini Image)"]
    Designer --> Publisher["Publisher Agent<br/>(Markdown, WP HTML, ZIP)"]
    Publisher --> CP2{"Human Checkpoint 2<br/>(Final Sign-Off & Audit Log)"}

    CP2 --> Ext["7 Extension Agents"]
    Ext --> Repurpose["Repurpose (Reels, X, LinkedIn, Newsletter, Stories)"]
    Ext --> Localize["Localization (Hindi/Hinglish, Gujarati, English + SRT)"]
    Ext --> BrandDeal["Brand-Deal (Rate Card + #ad Compliance)"]
    Ext --> Storyboard["Storyboard (Scenes, B-Roll, TTS Script)"]
    Ext --> Scheduler["Scheduler (Sandbox Queue)"]
    Ext --> Comments["Comment Agent (Replies + Escalations)"]
    Ext --> Analytics["Analytics Agent (Feeds Directives to Next Run)"]
    Analytics -.->|"Next Week Planning Directives"| Manager
```

See [DECISIONS.md](DECISIONS.md) for trade-offs behind LangGraph vs. CrewAI, Gemini (`LLMProvider`), TF-IDF-first RAG, human checkpoints, bounded revision loops, and explicit `MOCK` mode.

---

## Execution Modes: Live Gemini vs. Offline Demo (`MOCK`)

> **Transparency Note:** **Offline / Demo Mode uses deterministic mock outputs** implemented in [`studio/llm/demo_responses.py`](studio/llm/demo_responses.py). It does **not** call an LLM API. Instead, it exercises the real LangGraph `StateGraph` transitions, round-2 draft editing loop, pure-Python TF-IDF RAG retrieval, `#ad` compliance checks, per-agent telemetry (`logs/runs.jsonl`), and Markdown/HTML/ZIP exporters so CI and reviewers can test the full workflow with zero API keys.
>
> When you supply a `GEMINI_API_KEY` (via `.env` or the Streamlit sidebar) and disable Demo Mode, [`StudioLLMClient`](studio/llm/client.py) switches to live **Google Gemini** (`gemini-3.5-flash-lite` / `REVIEWER_MODEL=gemini-4-hydrogen`, `gemini-embedding-001` for RAG) with exponential-backoff retries, request timeouts, bounded JSON repair retries, output/thinking token caps (`MAX_OUTPUT_TOKENS=2048`, `THINKING_LEVEL=LOW`), optional Google Search grounding / Tavily search, and live HTTP URL citation verification.

---

## Screenshots (Agent Console UI)

### 1. Mission Control Landing, 15-Agent Team Rail & Mode Badge
![Studio Workspace](docs/screenshots/01_studio_landing.png)

### 2. Core Pipeline, Reviewer Score Ring & Live Trace Timeline
![Core Pipeline Output](docs/screenshots/02_core_pipeline_output.png)

### 3. Metrics, Per-Agent Cost/Latency Charts & Compliance Audit Log
![Metrics and Audit Log](docs/screenshots/03_metrics_and_audit.png)

---

## Evaluation & Benchmarks

### 1. Offline Smoke Tests (`MOCK`)
Executed via `python evals/run_evals.py --mode demo` across all **20 briefs** in [`evals/briefs.jsonl`](evals/briefs.jsonl) (4 per Pack; 13 English, 5 Hinglish, 2 Gujarati; 40 total runs comparing `(a) single_pass` vs `(b) full_loop`). Source artifact: [`evals/results/MOCK_20261206_130431_summary.md`](evals/results/MOCK_20261206_130431_summary.md).

> **MOCK LABEL:** Every row below is from deterministic offline mock execution (`mode=MOCK`, `$0.00000` real API spend, external URL fetch skipped—mock facts never count as verified). These verify orchestration, routing, and telemetry—not live LLM quality.

| Metric | (a) Single Pass (`MOCK`, Mean ± Std) | (b) Full Loop (`MOCK`, Mean ± Std) | Delta (b - a) |
| --- | :---: | :---: | :---: |
| Reviewer Score (/10) | 7.00 ± 0.00 | 9.00 ± 0.00 | +2.00 |
| Voice-Match Score (/10) | 7.00 ± 0.00 | 9.00 ± 0.00 | +2.00 |
| Verified Traceable Ratio (`mock_skipped`) | 0.0% ± 0.0% | 0.0% ± 0.0% | +0.0% |
| Revisions Used | 1.00 ± 0.00 | 2.00 ± 0.00 | +1.00 |
| Tokens / Run (mock fixture) | 5950.0 ± 0.0 | 8500.0 ± 0.0 | +2550.0 |
| Real API Cost / Run (USD) | \$0.00000 ± \$0.00000 | \$0.00000 ± \$0.00000 | +\$0.00000 |
| Wall-Clock Latency (s) | 0.118 ± 0.013 | 0.123 ± 0.013 | +0.005 |

### 2. Live Evaluation Results (Gemini)

**Status: Not yet run** (requires a live `GEMINI_API_KEY` in `.env`).

| Metric | (a) Single Pass (Live Mean ± Std) | (b) Full Loop (Live Mean ± Std) | Delta (b - a) |
| --- | :---: | :---: | :---: |
| Reviewer Score (/10) | *Not yet run* | *Not yet run* | — |
| Voice-Match Score (/10) | *Not yet run* | *Not yet run* | — |
| Verified Traceable Ratio (Live URL Check) | *Not yet run* | *Not yet run* | — |
| Revisions Used | *Not yet run* | *Not yet run* | — |
| Tokens / Run | *Not yet run* | *Not yet run* | — |
| Estimated Cost / Run (USD) | *Not yet run* | *Not yet run* | — |
| Wall-Clock Latency (s) | *Not yet run* | *Not yet run* | — |

To run the live evaluation safely starting with a 3-brief estimate:
```bash
python evals/run_evals.py --mode live --brief-ids cr_01_en,ed_02_hinglish,sb_03_guj --estimate-only
python evals/run_evals.py --mode live --brief-ids cr_01_en,ed_02_hinglish,sb_03_guj --blind-sheet
python evals/run_evals.py --mode live --write-main
```

### 3. Model Lifecycle, Pricing References & Free-Tier Privacy Notice
- **Active Defaults:** `GEMINI_MODEL=gemini-3.5-flash-lite` (`$0.30` input / `$2.50` output per 1M tokens), `REVIEWER_MODEL=gemini-4-hydrogen` (`$1.50` input / `$7.50` output per 1M tokens; Free Tier `$0`), `GEMINI_EMBED_MODEL=gemini-embedding-001` (`$0.15` input per 1M tokens), `GEMINI_IMAGE_MODEL=gemini-3.1-flash-image` (image generation disabled by default).
- **Deprecated Models Removed:** Legacy `gemini-2.5-flash` and `gemini-2.5-pro` (deprecated; auto-routed starting Dec 1, 2026), `text-embedding-004` (shut down Jan 14, 2026), and legacy Imagen 3/4 endpoints (`imagen-3.0-*` shut down Nov 10, 2025) are prohibited as defaults and tested against regression.
- **Official References:**
  - Deprecations & shutdown dates: https://ai.google.dev/gemini-api/docs/deprecations
  - Model pricing: https://ai.google.dev/gemini-api/docs/pricing
  - Models & capabilities: https://ai.google.dev/gemini-api/docs/models
  - Rate limits: https://ai.google.dev/gemini-api/docs/rate-limits
  - API key setup: https://aistudio.google.com/docs/api-key.md
- **Free-Tier Data Usage:** On the Google Gemini Free Tier, prompts and outputs may be used by Google to improve its products. Accordingly, **only synthetic briefs** (`evals/briefs.jsonl`, `evals/golden_cases.jsonl`) are used for evaluations—never private client data.

### 3. Golden Dataset & Judge Calibration
[`evals/golden_cases.jsonl`](evals/golden_cases.jsonl) holds **15 synthetic test cases (not human-validated)** across all 5 Packs and English, Hinglish, and Gujarati—covering known-good drafts, hallucinated stats, dead URLs, missing `#ad` disclosures, and weak CTAs. [`evals/calibrate_judge.py`](evals/calibrate_judge.py) checks golden pass/fail match rates and joins completed [`evals/human_ratings.csv`](evals/human_ratings.csv) rows (`>= 10` required; prints `not enough human ratings` otherwise) to compute **Pearson `r`**, **Spearman `rho`**, **MAE**, **mean bias (`judge - human`)**, **pass/fail agreement**, and **Cohen's `kappa`**.

```bash
# Offline synthetic golden checks + human calibration status (labeled MOCK)
python evals/calibrate_judge.py --mode demo

# Live Gemini Reviewer calibration (requires GEMINI_API_KEY and >= 10 completed human ratings)
python evals/calibrate_judge.py --mode live
```

- **What these numbers mean:** `r`/`rho` measure rank/linear alignment between the Reviewer and human ratings (`1–5` scaled to `1–10`); `mean_bias` shows whether the LLM judge grades more leniently (`> 0`) or harshly (`< 0`) than a human; `kappa` measures pass/fail agreement above chance.
- **What they do NOT mean:** Synthetic golden cases validate verifier/compliance plumbing, not real-world user preference; calibration runs with `n < 30` samples are only indicative.

---

## Limitations and Risks

- **Hallucinated sources & claim verification limits:** Live `extract_draft_claims` + `verify_citations` ([`studio/tools/web_search.py`](studio/tools/web_search.py)) inspects `edited_body` for **numbers, prices, percentages, dates, specs, and `[Fx]` citations**, checks each `[Fx]` sentence against its matching research fact and fetched HTTP URL (`< 400`, `difflib` + Unicode Devanagari/Gujarati token match), flags uncited factual sentences as `unverified`, and enforces `MIN_TRACEABLE_FACT_RATIO` (`0.80`) in `reviewer_node` (blocking `ready_for_publish` if unverified claims remain). **What it can miss:** purely qualitative assertions without numbers/tags (e.g., *"the camera feels smooth"*), heavily paraphrased claims, JS-rendered SPAs, or paywalled pages. In Demo Mode, mock facts are labeled `mock_skipped` and **never** counted as verified (`0%`), while the live gate is skipped.
- **Self-grading bias:** Using `REVIEWER_MODEL` (`gemini-4-hydrogen`) for the Reviewer means evaluation uses **a different model version from the same vendor** rather than the Writer (`gemini-3.5-flash-lite`), which helps reduce single-model self-grading bias—though same-vendor biases still remain, requiring spot-check calibration via [`evals/human_ratings.csv`](evals/human_ratings.csv).
- **Regional language quality (Hinglish & Gujarati):** The Localization agent runs back-translation fact checks and outputs `.srt` subtitles, but idiomatic Hinglish phrasing, Gujarati script nuance, and cultural tone still benefit from native-speaker review before publishing.
- **Privacy & multi-tenant isolation:** Agency client documents and RAG indices are stored separately on disk under `data/profiles/<profile_id>/`. However, running in live mode sends selected prompts and retrieved snippets to third-party APIs (Google Gemini, optional Tavily), Google Free Tier traffic may be used by Google for product improvement (so evaluations use synthetic briefs only), and the local Streamlit UI does not ship authentication or encryption-at-rest for enterprise multi-tenant hosting.
- **Voice-cloning consent & compliance:** Product specs mention optional creator voice cloning; this codebase intentionally outputs **TTS voiceover scripts and `.srt` subtitles only** and does not perform voice synthesis/cloning so creators retain explicit consent and rights control.

---

## Implemented Agents & Packs

### 8 Core Agents ([`studio/agents/core.py`](studio/agents/core.py) & [`studio/graph/workflow.py`](studio/graph/workflow.py))
- **Manager (Orchestrator):** Parses brief, active Pack, brand profile, and analytics directives; proposes topic angles.
- **Researcher:** Combines Google Search grounding / Tavily + web page reader + isolated per-profile RAG ([`studio/rag/store.py`](studio/rag/store.py)).
- **Strategist:** Chooses angle, SEO keywords, thumbnail concept, posting window, and outline.
- **Writer:** Drafts and revises content (receiving prior edited draft + Reviewer feedback on round 2+) strictly grounded in verified facts.
- **Editor:** Polishes copy and verifies claims deterministically against cited source URLs / RAG corpus.
- **Reviewer (Critic):** Scores 1–10 on accuracy, clarity, tone match, originality, and CTA strength using `REVIEWER_MODEL`; routes back to Writer within `MAX_REVISION_ROUNDS` & `DEFAULT_TOKEN_BUDGET`.
- **Designer:** Enforces a fixed brand visual style prefix across prompts and supports optional native Gemini image generation (`gemini-3.1-flash-image`, off by default).
- **Publisher:** Exports Markdown, WordPress HTML, Buffer CSV, `.srt` subtitles, and a `.zip` bundle ([`studio/tools/exporter.py`](studio/tools/exporter.py)).

### 7 Extension Agents ([`studio/agents/extensions.py`](studio/agents/extensions.py))
- **Repurpose:** 5 Reel scripts, X thread, LinkedIn post, newsletter draft, 7-day Story captions, and Pack extras.
- **Localization:** Hindi (with Hinglish), Gujarati, and English adaptations + back-translation fact check + `.srt` subtitles.
- **Brand-Deal:** Evaluates sponsor emails against rate card, drafts negotiation replies & scripts, and flags `#ad` compliance gaps.
- **Scheduler:** Proposes optimal posting slots in **sandbox mode** first before human approval.
- **Comment:** Drafts replies and flags leads/discrepancies needing personal human attention.
- **Analytics:** Turns performance metrics into plain-language insights and next-week `planning_directives`.
- **Storyboard:** Generates scene-by-scene shot lists, B-roll cues, and TTS voiceover scripts.

### Specification Documents
Original product & scenario specs live in [`docs/`](docs/):
- [`docs/1.Multi-Agent Content Studio Detailed Breakdown.pdf`](docs/1.Multi-Agent%20Content%20Studio%20Detailed%20Breakdown.pdf)
- [`docs/2.Scenario A Famous Creator's Week with the Agent.pdf`](docs/2.Scenario%20A%20Famous%20Creator's%20Week%20with%20the%20Agent.pdf)
- [`docs/3.How Others Can Use the Multi-Agent Content Studio.pdf`](docs/3.How%20Others%20Can%20Use%20the%20Multi-Agent%20Content%20Studio.pdf)

---

## Quick Start

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   # For linting and CI checks:
   pip install -r requirements-dev.txt
   ```
2. **Configure environment (optional for `MOCK` Demo Mode, required for Live Gemini):**
   ```bash
   cp .env.example .env
   # Set GEMINI_API_KEY=... (and optional TAVILY_API_KEY=...)
   ```
3. **Run the Streamlit app:**
   ```bash
   python -m streamlit run app.py
   ```
4. **Run linter & automated tests:**
   ```bash
   ruff check .
   python -m pytest -q
   ```
