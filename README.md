# Multi-Agent Content Studio

A full-stack **Multi-Agent Content Studio** built on **LangGraph**, **Google Gemini (`google-genai`)**, and **Streamlit** implementing the architecture, workflows, and modular Pack system described across the three project specification PDFs.

## Implemented Architecture

### 8 Core Agents (`studio/agents/core.py` & `studio/graph/workflow.py`)
1. **Manager (Orchestrator)** — Parses the brief, pack config, brand profile, and analytics directives; breaks work into tasks and proposes topic options.
2. **Researcher** — Gathers traceable facts (`[F1]`, `[F2]`, ...) via Google Search grounding / Tavily + web page reader (`httpx` + `BeautifulSoup`) + isolated per-profile **RAG** (`studio/rag/store.py`).
3. **Strategist** — Selects angle, tone, SEO keywords, thumbnail concept, optimal posting time, and outline.
4. **Writer** — Drafts strictly from verified Researcher notes and RAG voice samples.
5. **Editor** — Polishes structure/grammar, checks claims against Researcher notes, and computes `traceable_fact_ratio`.
6. **Reviewer (Critic)** — Scores 1–10 on accuracy, clarity, tone match, originality, and CTA strength; routes back to Writer/Editor up to `max_revision_rounds` (2–3) when below `pass_threshold` (default 8/10).
7. **Designer** — Reuses a fixed brand style prefix across image prompts for visual consistency (with optional Gemini Imagen generation).
8. **Publisher** — Exports Markdown, WordPress HTML, Buffer schedule CSV, `.srt` subtitles, and a `.zip` bundle.

### 7 Extension Agents (`studio/agents/extensions.py`)
- **Repurpose Agent** — 5 Reel scripts, X thread, LinkedIn post, newsletter draft, 7-day Story captions, and Pack extras.
- **Localization Agent** — Hindi (with Hinglish), Gujarati, and English adaptations + back-translation fact check + `.srt` subtitle files.
- **Brand-Deal Agent** — Evaluates sponsor emails against rate card, drafts negotiation replies & sponsored scripts, and enforces `#ad` compliance.
- **Scheduler Agent** — Proposes optimal posting slots in **sandbox mode** first before human approval.
- **Comment Agent** — Drafts replies and flags leads/errors requiring personal attention.
- **Analytics Agent** — Converts performance metrics into plain-language insights and feeds `planning_directives` into next week's Manager & Strategist.
- **Storyboard Agent** — Converts approved scripts into scene-by-scene shots, B-roll cues, and TTS voiceover scripts.

### 5 Modular Packs (`studio/packs/`)
- **Creator Pack** (pre-seeded with Aarav's Ahmedabad tech & lifestyle creator profile, rate card, and past scripts)
- **Small Business Pack** (pre-seeded with Rangoli Textile House, Surat)
- **Education Pack** (pre-seeded with Vidya STEM Academy)
- **Real Estate Pack** (pre-seeded with Skyline Homes Ahmedabad)
- **Agency Pack** (pre-seeded with isolated multi-client profiles: FinFlow Pay & Botanica Glow)

## Quick Start

1. Install dependencies (if not already installed):
   ```bash
   pip install -r requirements.txt
   ```
2. Optional: Copy `.env.example` to `.env` and set `GEMINI_API_KEY` (and optionally `TAVILY_API_KEY`). Without a key, the app runs seamlessly in **Demo / Offline Mode** so you can test the full LangGraph loop, all 5 Packs, and all 7 extensions immediately.
3. Launch the Streamlit Studio:
   ```bash
   streamlit run app.py
   ```
4. Run the automated test suite:
   ```bash
   pytest -q
   ```
