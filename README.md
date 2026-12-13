# AI Tech Consultant

Production-oriented multi-module engineering platform consisting of three independent backend AI services, an integrated React dashboard, and a shared evaluation framework.

## Architecture Overview

1. **Knowledge Brain (`knowledge-brain/`)** — Python + FastAPI (`http://localhost:8001`)
   - Single source of truth for Brilliant Directories support knowledge (`data/vectordb/`, 1,559 articles / 9,729 chunks).
   - Exposes ingestion, retrieval (`/api/knowledge/search`), grounded RAG Q&A (`/api/knowledge/ask`), stats, health, and expert feedback APIs.
2. **Inbox Agent (`inbox-agent/`)** — TypeScript + Node.js (`http://localhost:8002`)
   - Consumes Knowledge Brain via REST API to classify customer emails, detect prompt injections, draft grounded replies, and record human-in-the-loop feedback (`data/sync/inbox_feedback.json`).
   - Automatic email sending is intentionally disabled.
3. **Meeting-to-Scope Multi-Agent System (`meeting-to-scope/`)** — Python + FastAPI (`http://localhost:8003`)
   - Sequential 4-agent orchestration (Requirement Analyst → Product Researcher → Scope Estimator → Proposal Writer) plus Follow-up Scope Change Detection backed by persistent proposals (`data/sync/meeting_proposals/`).
   - Human approval (`pending_human_approval`) is mandatory on all proposals.
4. **Frontend Control Plane (`frontend/`)** — React + Vite + TypeScript (`http://localhost:5173`)
   - SaaS dashboard with 6 integrated views: Dashboard, Knowledge Brain, Inbox Agent, Meeting-to-Scope, Follow-up Analysis, and Evaluations.

## Prerequisites (Local One-Command Startup)

- **Python 3.11+** with dependencies installed (`knowledge-brain` and `meeting-to-scope`, including `uvicorn`, `fastapi`, `httpx`, `sentence-transformers`, `chromadb`, `google-genai`, `rapidocr-onnxruntime`, `Pillow`)
- **Node.js 22+** & `npm` with `node_modules` installed in `inbox-agent/` and `frontend/`
- Root `.env` configured from `.env.example` (e.g., `LLM_PROVIDER=gemini`, `GEMINI_API_KEY=...`, `GEMINI_MODEL=gemini-3.5-flash-lite`)

*(Note: `docker-compose.yml` is also included at the root, though on hosts without an active Docker daemon—or when loading root `./tests/evals/results/` and `./data/samples/` directly via Vite—use `python scripts/start.py`.)*

## One-Command Startup & Shutdown

Start **all four services** in dependency order (Knowledge Brain → Inbox Agent & Meeting-to-Scope → Frontend after backend health checks pass):

```powershell
python scripts/start.py
```

Platform wrappers:
- **Windows PowerShell:** `./scripts/dev.ps1`
- **macOS / Linux:** `./scripts/dev.sh`
- **Make:** `make dev`

**Shutdown:** Press `Ctrl+C` (or send `SIGTERM`) in the startup terminal. All child process trees are terminated cleanly in reverse startup order, preserving `data/vectordb/`, `data/sync/`, and `tests/evals/results/`. Logs are written to `data/sync/logs/`.

**Automated Readiness Self-Test:**
```powershell
python scripts/start.py --exit-after-ready
```

## Testing & Evaluations

```powershell
# Backend & shared tests
pytest knowledge-brain/tests -v
pytest meeting-to-scope/tests -v
npm --prefix inbox-agent test
pytest tests/evals/test_eval_framework.py tests/integration -v

# Frontend production build & tests
npm --prefix frontend run build
npm --prefix frontend test

# Evaluation runner & idempotent daily sitemap sync (see EVALS.md / DESIGN.md)
python -m tests.evals.runner --task all --mode mock --limit 5
python scripts/daily_sitemap_sync.py --direct --max-articles 25
```

## Documentation & Demo Guides
- [DESIGN.md](DESIGN.md) — System architecture, data tiers, safety gates, and known gaps
- [EVALS.md](EVALS.md) — Datasets, metrics, two-model live Gemini comparison (`3.5-flash-lite` vs `3.1-flash-lite`), and Claude status
- [AI_LOG.md](AI_LOG.md) — Engineering log and AI pair-programming verification notes
- [docs/demo-script.md](docs/demo-script.md) & [docs/meeting-roleplay-scripts.md](docs/meeting-roleplay-scripts.md) — <=10 min walkthrough and written meeting scripts (no recordings exist)
