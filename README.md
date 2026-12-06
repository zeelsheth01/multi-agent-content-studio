# Multi-Agent Content Studio

A modular **Multi-Agent Content Studio** built with **LangGraph**, **Google Gemini (`google-genai`)**, isolated per-profile **RAG**, and **Streamlit**. One shared core engine powers **5 specialized Packs** (Creator, Small Business, Education, Real Estate, Agency) and **7 extension agents** with human-in-the-loop checkpoints, traceable fact citations, and a bounded self-correcting review loop.

---

## Architecture

```mermaid
flowchart TD
    Brief["User Brief + Active Pack & Brand Profile"] --> Manager["Manager Agent (Orchestrator)"]
    Manager --> CP1{"Human Checkpoint 1<br/>(Approve Topic?)"}
    CP1 -->|Approved| Researcher["Researcher Agent<br/>(Web Search + Isolated RAG)"]
    Researcher --> Strategist["Strategist Agent<br/>(Angle, SEO, Outline, Timing)"]
    Strategist --> Writer["Writer Agent<br/>(Grounded in Facts & Voice)"]
    Writer --> Editor["Editor Agent<br/>(Fact-Check & Polish)"]
    Editor --> Reviewer["Reviewer / Critic Agent<br/>(1-10 Rubric + Compliance)"]
    Reviewer -->|"Score < 8 & Rounds < Max"| Writer
    Reviewer -->|"Score >= 8 or Max Rounds"| Designer["Designer Agent<br/>(Consistent Style Prompts / Imagen)"]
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

---

## Execution Modes: Live Gemini vs. Offline Demo (Mock Outputs)

> **Transparency Note:** **Offline / Demo Mode uses deterministic mock outputs** implemented in [`studio/llm/demo_responses.py`](studio/llm/demo_responses.py). It does **not** call an LLM API. Instead, it exercises the real LangGraph `StateGraph` transitions, `[7 -> 9]` Reviewer self-correction loop, pure-Python TF-IDF RAG retrieval, `#ad` compliance checks, metrics persistence, and Markdown/HTML/ZIP exporters so anyone can test the full application locally with zero API keys.
>
> When you supply a `GEMINI_API_KEY` (via `.env` or the Streamlit sidebar) and toggle Demo Mode off, [`StudioLLMClient`](studio/llm/client.py) switches all 15 agents to live **Google Gemini** (`gemini-2.5-flash` / `gemini-2.5-pro`) with structured Pydantic JSON outputs, optional Google Search grounding / Tavily web search, `text-embedding-004` RAG embeddings, and optional Imagen generation.

---

## Screenshots

### 1. Studio Workspace & Pack Selector
![Studio Workspace](docs/screenshots/01_studio_landing.png)

### 2. Core LangGraph Pipeline, Self-Correction Loop & Rubric
![Core Pipeline Output](docs/screenshots/02_core_pipeline_output.png)

### 3. Metrics Dashboard & Compliance Audit Log
![Metrics and Audit Log](docs/screenshots/03_metrics_and_audit.png)

---

## Benchmark Results Table (End-to-End 5-Pack Runs)

The table below records actual timed end-to-end runs executed across all 5 Packs via `studio/graph/workflow.py` (`max_revision_rounds=3`, `review_pass_threshold=8`) and persisted to `data/metrics_history.json`:

| Pack (`profile_id`) | Brief (Summary) | Mode | Reviewer Score (Initial → Final) | Revisions | Traceable Facts | Est. Tokens / Equiv. Flash Cost | Wall-Clock Latency |
| --- | --- | --- | --- | :---: | :---: | :---: | :---: |
| **Creator** (`aarav_ahmedabad`) | Budget smartphones under Rs 20,000 for 18–30 audience (funny/honest) | Offline Mock | `7 → 9` | 2 | 100% | 8,500 / \$0.00298 | 0.10 s |
| **Small Business** (`surat_silk_house`) | Navratri & Diwali festive campaign (IG, WhatsApp, Google Business) | Offline Mock | `7 → 9` | 2 | 100% | 8,500 / \$0.00298 | 0.09 s |
| **Education** (`vidya_coaching`) | 45-min lesson plan, 5 MCQs & flashcards on Newton's Laws | Offline Mock | `7 → 9` | 2 | 100% | 8,500 / \$0.00298 | 0.08 s |
| **Real Estate** (`skyline_ahmedabad_realty`) | 3 BHK SG Highway listing, 60s tour script & neighborhood guide | Offline Mock | `7 → 9` | 2 | 100% | 8,500 / \$0.00298 | 0.09 s |
| **Agency** (`pulse_agency_fintech`) | Q4 product launch calendar, LinkedIn article & client KPI summary | Offline Mock | `7 → 9` | 2 | 100% | 8,500 / \$0.00298 | 0.08 s |

*Note: Offline Mock runs validate graph routing, state persistence, RAG retrieval, and export latency without network LLM calls. When running in Live Gemini Mode, Tab 7 (`Metrics & Audit Log`) records actual Gemini token counts, latency, and estimated USD cost per run.*

---

## Implemented Agents & Packs

### 8 Core Agents ([`studio/agents/core.py`](studio/agents/core.py) & [`studio/graph/workflow.py`](studio/graph/workflow.py))
- **Manager (Orchestrator):** Parses brief, active Pack, brand profile, and analytics directives; proposes topic angles.
- **Researcher:** Combines Google Search grounding / Tavily + web page reader + isolated per-profile RAG ([`studio/rag/store.py`](studio/rag/store.py)).
- **Strategist:** Chooses angle, SEO keywords, thumbnail concept, posting window, and outline.
- **Writer:** Drafts strictly from verified Researcher facts (`[F1]`, `[F2]`, …) and RAG voice samples.
- **Editor:** Verifies claims against Researcher notes, computes `traceable_fact_ratio`, and polishes copy.
- **Reviewer (Critic):** Scores 1–10 on accuracy, clarity, tone match, originality, and CTA strength; routes back to Writer/Editor up to `max_revision_rounds` when below threshold.
- **Designer:** Enforces a fixed brand visual style prefix across prompts and supports Gemini Imagen generation.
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
   ```
2. **Configure environment (optional for Demo Mode, required for Live Gemini):**
   ```bash
   cp .env.example .env
   # Add GEMINI_API_KEY=... (and optional TAVILY_API_KEY=...)
   ```
3. **Run the Streamlit app:**
   ```bash
   streamlit run app.py
   ```
4. **Run automated tests:**
   ```bash
   python -m pytest -v
   ```
