from pathlib import Path

import httpx

from app.core.config import Settings, settings
from app.ingestion.checkpoint import CheckpointStore
from app.ingestion.diff_detector import ArticleRegistry, compute_content_hash
from app.ingestion.retry import RetryConfig
from app.ingestion.scraper import ArticleScraper
from app.ingestion.sitemap_tracker import SitemapTracker
from app.schemas.ingestion import BatchCheckpoint, IngestionRunResult


class IngestionPipeline:
    """Coordinates sitemap discovery, diffing, retries, checkpoints, and resumable batches."""

    def __init__(
        self,
        app_settings: Settings = settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        retry_config: RetryConfig | None = None,
    ) -> None:
        self.settings = app_settings
        effective_retry = retry_config or RetryConfig(
            max_attempts=app_settings.ingestion_max_retries,
            base_delay_seconds=app_settings.ingestion_retry_base_delay_seconds,
        )
        self.sitemap_tracker = SitemapTracker(
            app_settings.sync_dir,
            retry_config=effective_retry,
            transport=transport,
        )
        self.scraper = ArticleScraper(
            app_settings.raw_dir,
            retry_config=effective_retry,
            transport=transport,
        )
        self.checkpoint_store = CheckpointStore(app_settings.sync_dir)

    async def run(
        self,
        *,
        sitemap_source: str | None = None,
        max_articles: int | None = None,
        batch_size: int | None = None,
        resume_run_id: str | None = None,
    ) -> IngestionRunResult:
        effective_batch_size = batch_size or self.settings.ingestion_batch_size
        registry = ArticleRegistry(self.settings.sync_dir)

        if resume_run_id:
            checkpoint = self.checkpoint_store.load(resume_run_id)
            effective_source = checkpoint.sitemap_source
            discovery = await self.sitemap_tracker.discover_and_track(effective_source)
            entry_map = {e.url: e for e in discovery.entries}
            already_done = set(checkpoint.processed_urls)
            # Pending includes URLs not yet processed plus previously failed URLs
            pending_urls = [u for u in checkpoint.discovered_urls if u not in already_done]
            checkpoint.failed_urls = {}
            checkpoint.status = "running"
            self.checkpoint_store.save(checkpoint)
            is_partial_slice = max_articles is not None and len(checkpoint.discovered_urls) < len(discovery.entries)
        else:
            effective_source = sitemap_source or str(self.settings.default_sample_sitemap)
            discovery = await self.sitemap_tracker.discover_and_track(effective_source)
            entry_map = {e.url: e for e in discovery.entries}
            target_entries = discovery.entries[:max_articles] if max_articles else discovery.entries
            is_partial_slice = max_articles is not None and len(target_entries) < len(discovery.entries)
            pending_urls = [e.url for e in target_entries]
            checkpoint = self.checkpoint_store.create(
                sitemap_source=effective_source,
                sitemap_version=discovery.snapshot.version,
                batch_size=effective_batch_size,
                discovered_urls=pending_urls,
            )

        new_articles: list[str] = []
        updated_articles: list[str] = []
        unchanged_articles: list[str] = []
        restored_articles: list[str] = []
        processed_in_run = 0

        for start in range(0, len(pending_urls), effective_batch_size):
            batch = pending_urls[start : start + effective_batch_size]
            for url in batch:
                try:
                    raw_bytes = await self.scraper.fetch_bytes(url)
                    content_hash = compute_content_hash(raw_bytes)
                    entry = entry_map.get(url)
                    status, record = registry.upsert_fetched_article(
                        source_url=url,
                        content_hash=content_hash,
                        last_modified=entry.lastmod if entry else None,
                        raw_path_resolver=lambda aid, ver: str(
                            self.scraper.build_raw_path(aid, ver).relative_to(self.settings.data_dir)
                        )
                        if self.scraper.build_raw_path(aid, ver).is_relative_to(self.settings.data_dir)
                        else str(self.scraper.build_raw_path(aid, ver)),
                    )
                    if status in ("new", "updated", "restored"):
                        self.scraper.save_raw(record.article_id, record.version, raw_bytes)

                    if status == "new":
                        new_articles.append(record.article_id)
                    elif status == "updated":
                        updated_articles.append(record.article_id)
                    elif status == "restored":
                        restored_articles.append(record.article_id)
                    else:
                        unchanged_articles.append(record.article_id)

                    if url not in checkpoint.processed_urls:
                        checkpoint.processed_urls.append(url)
                    checkpoint.failed_urls.pop(url, None)
                    processed_in_run += 1
                except Exception as exc:  # noqa: BLE001 - record failure and keep batch resumable
                    checkpoint.failed_urls[url] = str(exc)

            checkpoint.next_index = len(checkpoint.processed_urls)
            checkpoint.status = "partial" if checkpoint.failed_urls else "running"
            registry.save()
            self.checkpoint_store.save(checkpoint)

        deleted_articles: list[str] = []
        if not checkpoint.failed_urls and not is_partial_slice:
            active_urls = {entry.url for entry in discovery.entries}
            deleted_records = registry.mark_deleted_missing(active_urls)
            deleted_articles = [r.article_id for r in deleted_records]
            registry.save()

        checkpoint.status = "partial" if checkpoint.failed_urls else "completed"
        self.checkpoint_store.save(checkpoint)

        return IngestionRunResult(
            run_id=checkpoint.run_id,
            sitemap_source=effective_source,
            sitemap_version=discovery.snapshot.version,
            sitemap_changed=discovery.changed,
            status=checkpoint.status,
            total_discovered=len(discovery.entries),
            processed_in_run=processed_in_run,
            new_articles=new_articles,
            updated_articles=updated_articles,
            unchanged_articles=unchanged_articles,
            restored_articles=restored_articles,
            deleted_articles=deleted_articles,
            failed_urls=checkpoint.failed_urls,
        )
