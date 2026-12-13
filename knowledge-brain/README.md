# Knowledge Brain (Python + FastAPI)

Central knowledge service (`http://localhost:8001`) exposing ingestion, semantic retrieval, grounded RAG Q&A, and expert feedback APIs backed by ChromaDB (`data/vectordb/`) and local `sentence-transformers` embeddings (`all-MiniLM-L6-v2`).

## Implemented Layers
- `app/ingestion/` — Async sitemap discovery (`sitemapindex`/`urlset`), `robots.txt` enforcement, exponential retry/backoff, resumable batch checkpoints, incremental SHA-256 diffing, deletion tombstones (`sync_pipeline.py`), and full corpus ingestion (`full_pipeline.py`: `1,559` live articles indexed, `1` genuine HTTP `404` recorded).
- `app/processing/` — HTML cleaning/parsing, sentence-preserving overlapping chunking (`chunker.py`, `9,729` chunks), selective image downloading and `manifest.json` linking (`image_linker.py`), plus offline pixel OCR (`vision_processor.py` via `rapidocr-onnxruntime` + `Pillow` binding extracted screenshot text into `ArticleChunk` records without paid APIs; existing 1,559 articles need a backfill re-index to include legacy local screenshots).
- `app/retrieval/` — Persistent ChromaDB vector store and article-diversified semantic retriever (`retriever.py`).
- `app/chatbot/` & `app/learning/` — Strictly grounded RAG Q&A with insufficient-evidence rejection (`service.py`) and local `FeedbackStore` (`trusted_for_retrieval=False`).
- `app/api/routes/` — FastAPI endpoints under `/api/knowledge/*`, `/api/v1/ingestion/*`, `/api/v1/learning/*`, and `/health`.

## Daily Sitemap Sync Setup
`POST /api/v1/ingestion/sync` and `python scripts/daily_sitemap_sync.py` are idempotent across repeat runs:
- **GitHub Actions:** `.github/workflows/daily-sitemap-sync.yml` runs daily at `02:00 UTC`.
- **Windows Task Scheduler:**
  ```powershell
  schtasks /Create /SC DAILY /TN "AITechConsultantDailySitemapSync" /TR "python C:\Users\acer\Desktop\ai-tech-consultant\scripts\daily_sitemap_sync.py --direct" /ST 02:00 /F
  ```

## Running & Testing
```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8001
pytest knowledge-brain/tests -v
```
