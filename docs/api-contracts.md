# API Contracts

## Knowledge Brain REST API (`http://localhost:8001`)

- `GET /health` & `GET /api/knowledge/health` — Service and ChromaDB vector-store status
- `GET /api/knowledge/stats` — Scraped, chunked, indexed article/chunk, and feedback counts
- `POST /api/knowledge/search` — Semantic retrieval returning top-`k` diversified chunks with citations
- `POST /api/knowledge/ask` — Grounded RAG Q&A with citations and insufficient-evidence guard
- `POST /api/knowledge/feedback` & `GET /api/knowledge/feedback` — Record/list expert feedback (`trusted_for_retrieval=false`)
- `POST /api/v1/ingestion/discover`, `/scrape`, `/full`, `/sync` — Sitemap discovery, scraping, full batch ingestion, and incremental diff/tombstone sync
- `GET /api/v1/ingestion/articles`, `/sitemaps`, `/checkpoints/{run_id}` — Sync metadata and checkpoint inspection
- `POST /api/v1/learning/feedback` — Submit expert correction record

## Inbox Agent REST API (`http://localhost:8002`)

- `GET /health` — Inbox Agent and Knowledge Brain connectivity status
- `GET /api/inbox/samples` — Load the 55 sample customer emails
- `POST /api/inbox/triage` — Classify category, priority, search queries, and escalation need
- `POST /api/inbox/draft` — Retrieve KB evidence and draft reply (`autoSendEnabled=false`)
- `POST /api/inbox/process` — Combined triage + grounded draft workflow
- `POST /api/inbox/feedback` & `GET /api/inbox/feedback/stats` — Record edits/approvals and compute per-category 20-approval autonomy eligibility

## Meeting-to-Scope REST API (`http://localhost:8003`)

- `GET /health` — Meeting-to-Scope and Knowledge Brain connectivity status
- `POST /api/scope/analyze-requirements` — Requirement Analyst extraction from transcript
- `POST /api/scope/generate-proposal` — Full 4-agent orchestration + persistent proposal storage (`pending_human_approval`)
- `GET /api/scope/proposals` & `GET /api/scope/proposals/{proposal_id}` — List/load saved baseline proposals
- `POST /api/scope/proposals/{proposal_id}/decision` & `GET /api/scope/proposals/{proposal_id}/decisions` — Persist/audit explicit human review decisions (`approved`, `changes_requested`, `rejected`; `auto_send_enabled=false`)
- `POST /api/scope/analyze-follow-up` — Requirement comparison, KB verification, scope deltas, deterministic hour calculation, and persisted revised proposal (`pending_human_approval`)
