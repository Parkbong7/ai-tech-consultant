# Data Directory

Runtime persistence and sample fixtures are separated by processing stage:

- `raw/` — Immutable raw scraped payloads (HTML/XML) captured during ingestion.
- `processed/` — Normalized, cleaned, and chunked article records.
- `images/` — Extracted image metadata manifests linked to parent `article_id` and `source_url`.
- `vectordb/` — Vector database persistence files.
- `sync/` — Ingestion state: sitemap version snapshots, article version metadata registry (`articles_index.json`), and resumable batch checkpoints.
- `samples/` — Offline sample sitemap, five sample technical articles, sample emails, and sample meeting transcripts.
