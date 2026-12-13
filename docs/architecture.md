# System Architecture

See [DESIGN.md](../DESIGN.md) for the complete architectural specification.

## Module Boundaries

1. **Knowledge Brain (`knowledge-brain/`, Python + FastAPI, `:8001`)**
   - Owns sitemap discovery, versioned ingestion, HTML parsing, image manifest linking, chunking, local `sentence-transformers` embeddings, persistent ChromaDB retrieval, grounded RAG Q&A, and expert feedback (`trusted_for_retrieval=False`).
   - Exposes REST endpoints under `/api/knowledge/*`, `/api/v1/ingestion/*`, and `/api/v1/learning/*`.
2. **Inbox Agent (`inbox-agent/`, TypeScript + Node.js, `:8002`)**
   - Consumes Knowledge Brain over HTTP (`KNOWLEDGE_BRAIN_API_URL`) without duplicating retrieval.
   - Implements triage, prompt-injection defense, grounded reply drafting, mandatory human approval (`autoSendEnabled=false`), and 20-unchanged-approval eligibility tracking.
3. **Meeting-to-Scope (`meeting-to-scope/`, Python + FastAPI, `:8003`)**
   - Sequential 4-agent pipeline (`RequirementAnalyst` -> `ProductResearcher` -> `ScopeEstimator` -> `ProposalWriter`) plus follow-up scope change detection backed by `ProposalStore`, consuming Knowledge Brain over HTTP.
4. **Frontend (`frontend/`, React + Vite + TypeScript, `:5173`)**
   - 6-route dashboard integrating all three backend services and read-only saved evaluation artifacts.

## Knowledge Brain Data Tiers

- `data/raw/` — Immutable raw scraped HTML documents
- `data/processed/` — Cleaned `ProcessedArticle` JSONs and `chunks/` JSONs
- `data/images/` — Selectively downloaded article images and `manifest.json` manifests linked via `article_id` and `source_url`
- `data/vectordb/` — Persistent ChromaDB vector store (`knowledge_chunks`)
- `data/sync/` — Discovered URLs, `articles_index.json` version/deletion registry, checkpoints, ingestion reports, `inbox_feedback.json`, and `meeting_proposals/`
