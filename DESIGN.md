# AI Tech Consultant — System Design (`DESIGN.md`)

## 1. Executive Architecture & Module Boundaries

The **AI Tech Consultant** platform is structured as three independent backend services behind an integrated React control plane, with a shared offline/live evaluation harness:

```text
+-------------------------------------------------------------------+
|  React Frontend (frontend/, Vite + TypeScript, Port 5173)         |
|  Routes: /  /knowledge  /inbox  /scope  /follow-up  /evaluations  |
+----+-----------------------+-----------------------+--------------+
     | HTTP REST             | HTTP REST             | HTTP REST
     v                       v                       v
+-----------------+   +-------------------+   +---------------------+
| Knowledge Brain |   | Inbox Agent       |   | Meeting-to-Scope    |
| Python/FastAPI  |   | TypeScript/Node   |   | Python/FastAPI      |
| Port 8001       |   | Port 8002         |   | Port 8003           |
+--------+--------+   +----+---------+----+   +----+-----------+----+
         ^                 |         |             |           |
         |   HTTP REST API |         |             | HTTP REST |
         +-----------------+         |             +-----------+
         |                           v                         v
+--------+--------+        +-------------------+   +---------------------+
| data/vectordb/  |        | data/sync/        |   | data/sync/          |
| data/processed/ |        | inbox_feedback.   |   | meeting_proposals/  |
| data/images/    |        | json              |   |                     |
+-----------------+        +-------------------+   +---------------------+
```

### Design Invariants
1. **Strict Service Isolation**: Task 2 (`inbox-agent/`) and Task 3 (`meeting-to-scope/`) never import `knowledge-brain/` modules, never instantiate embeddings or ChromaDB, and never read `data/processed/` directly. Every documentation query passes through `KnowledgeBrainClient` over HTTP (`KNOWLEDGE_BRAIN_API_URL`, default `http://127.0.0.1:8001`).
2. **Independent Python Namespaces**: Both `knowledge-brain` and `meeting-to-scope` use a top-level `app/` package so each runs in its own FastAPI process; `Makefile` and `scripts/start.py` invoke their `pytest` suites separately.
3. **Human-in-the-Loop Enforcement**: No external email or client proposal is ever dispatched automatically. Both Inbox drafts and Meeting-to-Scope proposals return mandatory review metadata (`requiresHumanApproval: true` / `approval_status: "pending_human_approval"`, `autoSendEnabled: false`).

---

## 2. Task 1 — Knowledge Brain (`knowledge-brain/`)

Knowledge Brain is the single source of truth for Brilliant Directories product documentation across five internal layers:

### 2.1 Five-Tier Data Architecture
- **`data/raw/`**: Immutable raw HTML documents cached during incremental sync (`{article_id}/v{version}.html`).
- **`data/processed/` & `data/processed/chunks/`**: Structured `ProcessedArticle` JSON records (`1,559` scraped articles) and sentence-aware chunk documents (`9,729` chunks).
- **`data/images/`**: Selectively downloaded article screenshots/diagrams and `manifest.json` files (`1,388` items) linked by `article_id` and `source_url`.
- **`data/vectordb/`**: Persistent local ChromaDB collection (`knowledge_chunks`, `9,729` vectors).
- **`data/sync/`**: Discovery manifest (`discovered_urls.json`, `1,719` URLs), article version registry (`articles_index.json`), checkpoints (`checkpoints/*.json`), full-run audit reports (`reports/full_ingestion_097a4bdfa7df.json`), embedding checkpoints (`embedding_checkpoint.json`), and KB feedback (`feedback.json`).

### 2.2 Ingestion, Diffing, Deletion & Image Handling
- **Discovery & Crawling Restraint**: `SitemapDiscoveryService` and `SitemapTracker` parse XML `<urlset>` and nested `<sitemapindex>` trees safely, deduplicate URLs, check `robots.txt` (`RobotsChecker`), enforce bounded concurrency (`INGESTION_MAX_CONCURRENCY=3`) and request delays (`0.5s`), and retry transient errors with exponential backoff (`RetryConfig`).
- **Incremental Content Hashing & Deletion Tombstones**: `ArticleRegistry` tracks `article_id` (16-char SHA-256 of canonical URL), SHA-256 `content_hash`, integer `version`, `last_modified`, `is_deleted`, and `deleted_at`. When running full sync via `IngestionPipeline` (`POST /api/v1/ingestion/sync`), articles whose URL disappears from a complete sitemap are tombstoned (`mark_deleted_missing`) and restored if they return later.
- **Full Corpus Run**: `FullIngestionPipeline` (`full_pipeline.py`) filtered `1,719` discovered sitemap URLs via `ARTICLE_URL_PATTERN` into `1,560` valid support articles (excluding `159` portal/category/folder URLs), scraping and indexing `1,559` live articles while preserving the genuine `HTTP 404` URL (`.../12000030833-800-essential-business-categories`) in `full_ingestion_097a4bdfa7df.json` rather than silently deleting it.
- **Screenshot OCR (`VisionProcessor`)**: Newly ingested articles run offline pixel-level OCR via `rapidocr-onnxruntime` + `Pillow` (`VisionProcessor.interpret`) on downloaded screenshots (`0.1–4.0s` per image during ingestion only, zero query-time impact), handling corrupt/missing/unsupported formats safely and appending `[Screenshot OCR]` text into `ArticleChunk` text with preserved `article_id`, `source_url`, and `image_url` citations. Metadata-only fallbacks never claim `ocr_status="extracted"`.
- **Chunking, Local Embeddings & Article Diversification**: `ArticleChunker` splits text at sentence boundaries (`800` chars, `150` overlap), preserving `title`, `headings`, `source_url`, image references, and extracted OCR text. Embeddings run locally without external paid APIs using cached `sentence-transformers` (`all-MiniLM-L6-v2` via `@lru_cache` in `providers/factory.py`). During query time, `SemanticRetriever.search()` over-fetches `min(max(top_k * 2, top_k), 25)` candidates and caps at `2` chunks per `article_id` (`_diversify_by_article`) so multi-document topics surface secondary articles instead of being crowded out by one long guide.

### 2.3 Grounded RAG Chatbot & Expert Feedback
- `RAGChatbotService` enforces `GROUNDED_SYSTEM_PROMPT`, drops chunks below `RAG_MIN_RELEVANCE_SCORE=0.25`, and short-circuits to `INSUFFICIENT_EVIDENCE_MESSAGE` when retrieved evidence is empty or model output signals insufficient facts—ensuring `grounded=false`, `insufficient_evidence=true`, and `citations=[]` for unsupported queries.
- `FeedbackStore` (`POST /api/knowledge/feedback`, `POST /api/v1/learning/feedback`) records human corrections locally while strictly forcing `trusted_for_retrieval=False` so unverified feedback cannot silently poison vector retrieval.

---

## 3. Task 2 — Inbox Agent (`inbox-agent/`)

Implemented in strict ESM TypeScript on Node.js (`8002`), Inbox Agent processes inbound customer emails through four decoupled services:

1. **Knowledge Brain Client (`clients/knowledgeBrainClient.ts`)**: Typed `fetch` wrapper against `/api/knowledge/health`, `/api/knowledge/search`, and `/api/knowledge/ask` with a `25,000 ms` timeout budget and distinct `KnowledgeBrainError` / `KnowledgeBrainTimeoutError` handling.
2. **Email Triage Engine (`services/triageService.ts`)**: Classifies emails into 7 categories (`product_how_to`, `account_billing`, `bug_incident`, `sales_scoping`, `feature_request`, `spam`, `other`) and 4 priorities (`low`, `medium`, `high`, `urgent`), extracts 1–3 search queries, and runs deterministic `hasPromptInjectionAttempt()` guards. Prompt-injection strings, billing, sales, urgent issues, and vague `"Help"` emails deterministically force `requiresHumanAttention=true`.
3. **Grounded Reply Drafter (`services/draftService.ts`)**: Skips pure spam without LLM generation (`skipped_spam_or_irrelevant`), retrieves up to 6 deduplicated chunks (`topKPerQuery=5`), wraps untrusted email/doc text inside explicit `<untrusted_*>` delimiters, validates output against leakage markers (`SYSTEM RULE`, `GEMINI_API_KEY`, etc.), preserves KB article citations, and falls back to `buildInsufficientEvidenceReply` when retrieved evidence is weak.
4. **Feedback Learning & 20-Approval Rule (`services/feedbackService.ts`)**: Persists original vs edited drafts atomically to `data/sync/inbox_feedback.json`. Per category, `FeedbackService` computes `consecutiveUnchangedCount`, `correctionRate`, and `qualityTrend`:
   - `autonomyEligible` becomes `true` only once `consecutiveUnchangedCount >= 20` **and** `recentCorrectionRate < 0.20` **and** `qualityTrend !== "declining"`.
   - Any edited draft resets that category's streak to `0`, and a quality decline revokes eligibility with `eligibilityRevokedReason`.
   - `autoSendEnabled` remains hardcoded to `false`: eligibility measures reviewer trust but never triggers autonomous sending.
5. **Sample Dataset & Routes**: Backed by 55 realistic JSON emails in `data/samples/emails/sample_emails.json` (`GET /api/inbox/samples`, `POST /api/inbox/triage`, `POST /api/inbox/draft`, `POST /api/inbox/process`, `POST /api/inbox/feedback`, `GET /api/inbox/feedback/stats`).

---

## 4. Task 3 — Meeting-to-Scope (`meeting-to-scope/`)

Implemented in Python + FastAPI (`8003`), Meeting-to-Scope avoids monolithic prompting by passing validated Pydantic contracts across cooperating agents:

```text
MeetingTranscriptInput
  -> [1] RequirementAnalystAgent  (requirements, priorities, assumptions, ambiguities)
  -> [2] ProductResearcherAgent   (Bounded concurrent KnowledgeBrainClient.search -> supported/partial/unsupported/unknown + citations)
  -> [3] ScopeEstimatorAgent      (configuration vs custom_development items + min/max hours; no rates/prices)
  -> [4] ProposalWriterAgent      (non-technical client proposal + pending_human_approval)
  -> ProposalStore                (persists baseline JSON in data/sync/meeting_proposals/)
```

### Follow-Up Scope Change Detection
`POST /api/scope/analyze-follow-up` executes `FollowUpOrchestrator`:
1. Loads the baseline proposal from `ProposalStore` (matching `original_proposal_id` and `original_meeting_id`, returning `404` when absent).
2. `FollowUpAnalystAgent` compares baseline requirements against the follow-up transcript, tagging each item `unchanged`, `modified`, `newly_added`, or `removed` with original ID linkage.
3. New or modified items are researched live via `ProductResearcherAgent` against Knowledge Brain before classifying scope impact (`already_covered`, `additional_configuration`, `additional_custom_development`, `out_of_scope`—requiring explicit `out_of_scope_evidence`).
4. **Deterministic Arithmetic**: Revised hour totals and deltas (`delta = revised - original`) are calculated deterministically in Python (`follow_up_analyst.py`), never delegated to unverified LLM math, yielding a `RevisedProposal` locked to `approval_status="pending_human_approval"`.

---

## 5. AI Provider Abstraction, Security & One-Command Runtime

- **Replaceable Providers**: Every module separates provider interfaces from services (`LLMProvider` in Python/TypeScript). Embeddings default to local `sentence-transformers`; text generation uses `gemini` (`gemini-3.5-flash-lite`) via root `.env` (`GEMINI_API_KEY`) for development, while `claude` (`ANTHROPIC_API_KEY`) is wired in every factory (`ClaudeLLMProvider` / `UnsupportedLLMProviderError`) so unconfigured Claude raises an explicit error rather than silently falling back.
- **Integrated Frontend (`frontend/`)**: Lightweight React + Vite + TypeScript SaaS dashboard (`5173`) exposing Dashboard, Knowledge Brain, Inbox Agent, Meeting-to-Scope, Follow-up Analysis, and Evaluations (`/__evals/summary`, `/__samples/meeting`, `/__samples/followups` Vite middleware reading repo artifacts read-only).
- **One-Command Orchestration (`scripts/start.py`)**: Centrally loads `.env` and persistent `data/` paths without printing secrets, checks prerequisites and busy ports, compiles `inbox-agent/dist` if stale, boots Knowledge Brain (`8001`), waits for `/api/knowledge/health`, boots Inbox Agent (`8002`) + Meeting-to-Scope (`8003`), waits for `/health`, and starts Frontend (`5173`), terminating child process trees in reverse order on `Ctrl+C`.

---

## 6. Latency Profiling & Performance Optimizations

End-to-end profiling uncovered four concrete runtime bottlenecks that were resolved without reducing citation coverage, groundedness, or safety gates:

1. **Knowledge Brain Startup Warmup & Handle Reuse**: `ChromaVectorStore` was previously instantiated on every `/search`, `/ask`, `/health`, and `/stats` request, and `SentenceTransformerEmbeddingProvider` lazily probed HuggingFace Hub on first query. Caching `ChromaVectorStore` via `@lru_cache`, trying `local_files_only=True` first, caching `distinct_article_count()` keyed on collection size, offloading CPU retrieval to `asyncio.to_thread`, reusing `genai.Client` across requests, and warming embeddings/ChromaDB during FastAPI `lifespan` startup reduced cold `/search` from `495.5 ms` to `189.3 ms` (`58–83 ms` warm) without blocking the event loop.
2. **Inbox Agent Concurrent Evidence Retrieval**: `DraftService.retrieveEvidence()` previously awaited up to 3 `knowledgeClient.search()` requests sequentially. Parallelizing them with `Promise.all`, reusing singleton `TriageService` / `DraftService` / `GoogleGenAI` instances across HTTP requests, bounding `health()` probes to `3,000 ms`, and adding transient `429`/`503` backoff in `GeminiProvider` reduced `/triage` average latency (`1,937.8 ms` -> `1,165.6 ms`).
3. **Meeting-to-Scope Concurrent Research & Redundant `/ask` Elimination**: `ProductResearcherAgent` originally ran every extracted requirement serially and invoked both `KnowledgeBrainClient.search()` and `KnowledgeBrainClient.ask()` (triggering an extra Gemini synthesis inside Knowledge Brain before running a second Gemini classification locally). On a 6-requirement transcript, Stage 2 alone consumed `78.58 s` (`107.36 s` total, exceeding 90s client timeouts). Skipping redundant `/ask` calls when `llm_provider` is configured (while preserving `/search` citations and non-LLM fallback), bounding per-requirement concurrency via `asyncio.Semaphore(3)`, pooling keep-alive `httpx.AsyncClient` instances per event loop (`WeakKeyDictionary`), and caching `genai.Client` cut Stage 2 from `78.58 s` to `3.45 s` and full pipeline execution to `16.6–25.5 s` with `100%` citation preservation.
4. **Frontend Progress Visibility**: `LoadingState.tsx` now displays live step details and an elapsed-second indicator on Knowledge Brain, Inbox Agent, Meeting-to-Scope, and Follow-up pages.

---

## 7. Delivery Matrix, Limitations & Remaining Actions

1. **Implemented & Tested**: Grounded KB RAG & ingestion (`27` tests), Inbox triage/drafting/20-approval loop (`47` tests), Meeting-to-Scope 4-agent workflow + follow-up deltas + human review decisions (`approve`, `changes_requested`, `rejected` with `auto_send_enabled=false`, `18` tests), React 6-route UI + `ProposalReviewPanel` (`6` tests), RapidOCR pixel extraction into searchable chunks, and idempotent `daily_sitemap_sync.py` + GitHub Actions YAML validation (`11` shared integration/eval tests). Note: existing `1,559` articles were indexed prior to RapidOCR integration; re-chunking/re-indexing would backfill OCR across the existing `1,388` local image assets.
2. **Implemented, Not Activated**: Daily sitemap sync automation (`.github/workflows/daily-sitemap-sync.yml` and Windows `schtasks` command) is tested locally against sample data and YAML-validated, not yet activated on a scheduled production runner.
3. **Model Comparison & Quota Limits**: Two-model empirical comparison across all `64` cases (`gemini-3.5-flash-lite` primary vs `gemini-3.1-flash-lite` secondary, plus a `20 RPD` cap probe on `gemini-3.5-flash`) is recorded in `EVALS.md`. Claude remains `Not Run` without `ANTHROPIC_API_KEY`, and per-request REST JSON `token_usage` / `estimated_cost_usd` fields stay `null` until REST responses forward usage metadata.
4. **Requires User Involvement**: Supplying `ANTHROPIC_API_KEY` if Claude benchmarking is desired, registering the host scheduler task, and recording the live demo + role-play meeting videos using `docs/demo-script.md` and `docs/meeting-roleplay-scripts.md`.
