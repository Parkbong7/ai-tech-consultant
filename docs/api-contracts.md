# API Contracts

## Knowledge Brain REST API (`http://localhost:8001`)

- `GET /health` — Service health status
- `POST /api/v1/ingestion/sync` — Trigger sitemap discovery and resumable batch ingestion
- `GET /api/v1/ingestion/articles` — List tracked article version metadata
- `GET /api/v1/ingestion/checkpoints/{run_id}` — Inspect batch checkpoint state
- `POST /api/v1/retrieval/search` — *(Planned)* Semantic/hybrid search
- `POST /api/v1/chat/ask` — *(Planned)* Grounded RAG Q&A
- `POST /api/v1/learning/feedback` — *(Planned)* Submit answer feedback & knowledge gaps
