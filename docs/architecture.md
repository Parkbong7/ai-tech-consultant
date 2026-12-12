# System Architecture

## Module Boundaries

1. **Knowledge Brain (`knowledge-brain/`)** — Python + FastAPI
   - Owns ingestion, processing, vision interpretation, embedding/vector retrieval, chatbot Q&A, and learning feedback.
   - Exposes REST endpoints under `/api/v1/*`.
2. **Inbox Agent (`inbox-agent/`)** — TypeScript
   - Consumes Knowledge Brain over HTTP (`KNOWLEDGE_BRAIN_API_URL`) without sharing code or directly accessing `data/`.
3. **Meeting-to-Scope (`meeting-to-scope/`)** — Python
   - Multi-agent system consuming Knowledge Brain over HTTP (`KNOWLEDGE_BRAIN_API_URL`).
4. **Frontend (`frontend/`)** — React + TypeScript
   - Lightweight UI communicating with backend services over REST.

## Knowledge Brain Data Tiers

- `data/raw/` — Immutable raw scraped HTML/XML documents
- `data/processed/` — Cleaned & chunked article representations
- `data/images/` — Image metadata linked via `article_id` and `source_url`
- `data/vectordb/` — Vector index persistence
- `data/sync/` — Sitemap versions, article version metadata (`article_id`, `content_hash`, `version`, `last_modified`, `is_deleted`), and resumable batch checkpoints
