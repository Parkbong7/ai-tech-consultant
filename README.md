# AI Tech Consultant

Production-oriented multi-module engineering platform consisting of three independent backend services and a lightweight React frontend.

## Architecture Overview

1. **Knowledge Brain (`knowledge-brain/`)** — Python + FastAPI  
   Single source of truth for organizational knowledge. Exposes a REST API for ingestion, retrieval, chatbot Q&A, and feedback/learning.
   - `ingestion/` — Sitemap discovery & version tracking, content hashing, incremental updates, deleted-article handling, retry handling, checkpoints, and resumable batch processing.
   - `processing/` — Parsing, chunking, image-article linking, and screenshot interpretation (`vision_processor.py`).
   - `retrieval/` — Embedding indexing and vector search.
   - `chatbot/` — Grounded RAG Q&A orchestration.
   - `learning/` — Feedback capture and knowledge-gap tracking.
   - `providers/` — Separated LLM generation (`mock` / `claude`) and embedding (`sentence-transformers` / `mock`) providers.

2. **Inbox Agent (`inbox-agent/`)** — TypeScript  
   Independent service for inbox triage and response drafting. Consumes Knowledge Brain via its REST API.

3. **Meeting-to-Scope Multi-Agent System (`meeting-to-scope/`)** — Python  
   Independent multi-agent service that converts meeting transcripts into structured technical scope artifacts. Consumes Knowledge Brain via its REST API.

4. **Frontend (`frontend/`)** — React + TypeScript (Vite)  
   Lightweight web UI connecting to the module APIs.

## Repository Layout

```text
├── knowledge-brain/     # Module 1: Python + FastAPI Knowledge Brain
├── inbox-agent/         # Module 2: TypeScript Inbox Agent
├── meeting-to-scope/    # Module 3: Python Multi-Agent Scope System
├── frontend/            # Lightweight React + TypeScript UI
├── data/                # Separated raw, processed, images, vectordb, sync & sample data
├── docs/                # Architecture, API contracts, ADRs
├── tests/               # Cross-module integration & AI evaluation suites
└── scripts/             # Local one-command launch scripts
```

## Quickstart (One-Command Execution)

### Option 1: Docker Compose
```bash
cp .env.example .env
docker compose up --build
```

### Option 2: Local Dev Scripts
- **Windows (PowerShell):** `./scripts/dev.ps1`
- **macOS / Linux:** `./scripts/dev.sh`
- **Make:** `make dev`

## Current Implementation Status

- Repository skeleton, separated data directories, provider abstractions, and evaluation test structure are initialized.
- **Active implementation:** Knowledge Brain ingestion pipeline (`knowledge-brain/app/ingestion/`) supporting sitemap discovery, version tracking, content hashing, retries, checkpoints, resumable batches, incremental updates, and deleted-article detection.
