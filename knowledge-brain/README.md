# Knowledge Brain (Python + FastAPI)

Central knowledge service exposing a FastAPI REST API for ingestion, processing, retrieval, chatbot Q&A, and learning feedback.

## Current Scope
- **Implemented:** `app/ingestion/` (sitemap discovery, version tracking, content hashing, retry handling, checkpoints, resumable batch processing, incremental updates, and deleted-article handling).
- **Structured Placeholders:** `app/processing/` (including `vision_processor.py`), `app/retrieval/`, `app/chatbot/`, `app/learning/`, and `app/providers/` (separated LLM and embedding interfaces).
