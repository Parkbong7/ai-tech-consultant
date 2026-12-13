import argparse
import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import re
from typing import Literal

import httpx
from pydantic import BaseModel, Field

from app.core.config import Settings, settings
from app.ingestion.checkpoint import CheckpointStore
from app.ingestion.diff_detector import (
    ArticleRegistry,
    compute_article_id,
    compute_content_hash,
)
from app.ingestion.retry import RetryConfig
from app.ingestion.scraper import ArticleScraper, ImageFetchSkipped, RobotsBlockedError
from app.ingestion.sitemap_discovery import SitemapDiscoveryConfig, SitemapDiscoveryService
from app.processing.chunker import ArticleChunker, ChunkingConfig
from app.processing.image_linker import ImageLinker, should_download_image
from app.processing.parser import ArticleHtmlParser, _parse_datetime
from app.processing.vision_processor import VisionProcessor
from app.providers.embeddings.base import EmbeddingProvider
from app.providers.factory import get_embedding_provider
from app.retrieval.indexer import EmbeddingCheckpointStore, VectorIndexer
from app.retrieval.vector_store import ChromaVectorStore
from app.schemas.article import ArticleImageReference, ProcessedArticle
from app.schemas.ingestion import DiscoveredUrlsDocument, SitemapEntry
from app.schemas.retrieval import ArticleChunk, ArticleChunksDocument

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def is_valid_article_url(url: str, pattern: re.Pattern[str]) -> bool:
    return bool(pattern.match(url.strip()))


@dataclass(frozen=True)
class FullIngestionConfig:
    discovered_urls_path: Path = settings.sync_dir / "discovered_urls.json"
    article_url_pattern: str = settings.article_url_pattern
    batch_size: int = settings.full_ingestion_batch_size
    max_articles: int | None = None
    max_concurrency: int = settings.ingestion_max_concurrency
    user_agent: str = settings.crawler_user_agent
    timeout_seconds: float = settings.ingestion_timeout_seconds
    request_delay_seconds: float = settings.ingestion_request_delay_seconds
    respect_robots_txt: bool = settings.respect_robots_txt
    max_retries: int = settings.ingestion_max_retries
    retry_base_delay_seconds: float = settings.ingestion_retry_base_delay_seconds
    max_images_per_article: int = settings.max_images_per_article
    max_image_bytes: int = settings.max_image_bytes
    download_images: bool = True
    enable_image_ocr: bool = True
    verify_content_changes: bool = False
    refresh_sitemap: bool = False
    sitemap_url: str | None = None


class FullIngestionRequest(BaseModel):
    batch_size: int = Field(default=25, ge=1, le=200)
    max_articles: int | None = Field(default=None, ge=1)
    max_concurrency: int | None = Field(default=None, ge=1, le=10)
    resume_run_id: str | None = None
    verify_content_changes: bool = False
    refresh_sitemap: bool = False
    download_images: bool = True


class FullIngestionResult(BaseModel):
    run_id: str
    status: Literal["running", "completed", "partial"]
    batch_size: int
    discovered_count: int
    valid_article_count: int
    excluded_non_article_count: int
    already_processed_count: int
    newly_scraped_count: int
    updated_count: int
    skipped_unchanged_count: int
    skipped_robots_count: int
    chunks_generated_count: int
    indexed_chunks_count: int
    failed_count: int
    collection_count: int
    failed_urls: dict[str, str] = Field(default_factory=dict)
    skipped_urls: dict[str, str] = Field(default_factory=dict)
    report_path: str | None = None


class FullIngestionPipeline:
    """End-to-end resumable ingestion: filter -> scrape -> parse -> chunk -> embed -> ChromaDB."""

    def __init__(
        self,
        app_settings: Settings = settings,
        *,
        config: FullIngestionConfig | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        embedding_provider: EmbeddingProvider | None = None,
    ) -> None:
        self.settings = app_settings
        self.config = config or FullIngestionConfig(
            discovered_urls_path=app_settings.sync_dir / "discovered_urls.json",
            article_url_pattern=app_settings.article_url_pattern,
            batch_size=app_settings.full_ingestion_batch_size,
            max_concurrency=app_settings.ingestion_max_concurrency,
            user_agent=app_settings.crawler_user_agent,
            timeout_seconds=app_settings.ingestion_timeout_seconds,
            request_delay_seconds=app_settings.ingestion_request_delay_seconds,
            respect_robots_txt=app_settings.respect_robots_txt,
            max_retries=app_settings.ingestion_max_retries,
            retry_base_delay_seconds=app_settings.ingestion_retry_base_delay_seconds,
            max_images_per_article=app_settings.max_images_per_article,
            max_image_bytes=app_settings.max_image_bytes,
        )
        self.transport = transport
        retry_cfg = RetryConfig(
            max_attempts=self.config.max_retries,
            base_delay_seconds=self.config.retry_base_delay_seconds,
        )
        self.scraper = ArticleScraper(
            app_settings.raw_dir,
            retry_config=retry_cfg,
            transport=transport,
            user_agent=self.config.user_agent,
            timeout_seconds=self.config.timeout_seconds,
            request_delay_seconds=self.config.request_delay_seconds,
            respect_robots_txt=self.config.respect_robots_txt,
        )
        self.parser = ArticleHtmlParser()
        self.image_linker = ImageLinker(app_settings.images_dir, app_settings.data_dir)
        self.vision_processor = VisionProcessor()
        self.chunker = ArticleChunker(
            ChunkingConfig(
                chunk_size=app_settings.chunk_size,
                chunk_overlap=app_settings.chunk_overlap,
            )
        )
        self.embedding_provider = embedding_provider or get_embedding_provider(app_settings)
        self.vector_store = ChromaVectorStore(
            app_settings.vectordb_dir,
            collection_name=app_settings.chroma_collection_name,
        )
        self.embedding_checkpoints = EmbeddingCheckpointStore(app_settings.sync_dir)
        self.checkpoint_store = CheckpointStore(app_settings.sync_dir)

    def _relative_to_data(self, path: Path) -> str:
        if path.is_relative_to(self.settings.data_dir):
            return str(path.relative_to(self.settings.data_dir)).replace("\\", "/")
        return str(path)

    def _processed_path(self, article_id: str) -> Path:
        return self.settings.processed_dir / f"{article_id}.json"

    def _chunks_path(self, article_id: str) -> Path:
        return self.settings.chunks_dir / f"{article_id}.json"

    def _is_already_scraped_and_indexed(
        self,
        entry: SitemapEntry,
        *,
        registry: ArticleRegistry,
        embedding_state,
    ) -> bool:
        record = registry.get_by_url(entry.url)
        if record is None or record.is_deleted:
            return False

        if entry.lastmod is not None and entry.lastmod > record.last_modified:
            return False

        processed_file = self._processed_path(record.article_id)
        chunks_file = self._chunks_path(record.article_id)
        if not processed_file.exists() or not chunks_file.exists():
            return False

        try:
            chunks_doc = ArticleChunksDocument.model_validate(
                json.loads(chunks_file.read_text(encoding="utf-8"))
            )
        except Exception:  # noqa: BLE001
            return False

        if not chunks_doc.chunks:
            return False

        for chunk in chunks_doc.chunks:
            cp_entry = embedding_state.entries.get(chunk.chunk_id)
            if (
                cp_entry is None
                or cp_entry.status != "indexed"
                or cp_entry.chunk_hash != chunk.chunk_hash
                or cp_entry.model_name != self.embedding_provider.model_name
            ):
                return False

        return True

    async def _process_images(
        self,
        *,
        article_id: str,
        source_url: str,
        extracted_images: list,
    ) -> list[ArticleImageReference]:
        references: list[ArticleImageReference] = []
        downloaded_count = 0

        for raw_img in extracted_images:
            ref = self.image_linker.build_reference(
                article_id=article_id,
                source_url=source_url,
                extracted=raw_img,
            )
            if not self.config.download_images:
                references.append(ref.model_copy(update={"skipped_reason": "download_disabled"}))
                continue
            if downloaded_count >= self.config.max_images_per_article:
                references.append(ref.model_copy(update={"skipped_reason": "max_images_per_article"}))
                continue

            allowed, reason = should_download_image(ref.image_url)
            if not allowed:
                references.append(ref.model_copy(update={"skipped_reason": reason}))
                continue

            try:
                img_bytes, content_type = await self.scraper.fetch_image(
                    ref.image_url,
                    max_bytes=self.config.max_image_bytes,
                )
                local_path = self.image_linker.save_image_bytes(
                    article_id=article_id,
                    image_id=ref.image_id,
                    image_url=ref.image_url,
                    content_type=content_type,
                    content=img_bytes,
                )
                downloaded_count += 1
                ocr_status: str | None = None
                ocr_text: str | None = None
                if self.config.enable_image_ocr:
                    vision = await self.vision_processor.interpret(
                        image_id=ref.image_id,
                        article_id=article_id,
                        source_url=source_url,
                        image_url=ref.image_url,
                        image_bytes=img_bytes,
                        content_type=content_type,
                        alt_text=ref.alt_text,
                        caption=ref.caption,
                    )
                    ocr_status = vision.ocr_status
                    ocr_text = vision.extracted_text if vision.ocr_status == "extracted" else None
                references.append(
                    ref.model_copy(
                        update={
                            "local_path": local_path,
                            "downloaded": True,
                            "content_type": content_type,
                            "byte_size": len(img_bytes),
                            "ocr_status": ocr_status,
                            "ocr_text": ocr_text,
                        }
                    )
                )
            except (RobotsBlockedError, ImageFetchSkipped) as exc:
                references.append(ref.model_copy(update={"skipped_reason": str(exc)}))
            except Exception as exc:  # noqa: BLE001
                references.append(ref.model_copy(update={"skipped_reason": f"download_error:{exc}"}))

        if references:
            self.image_linker.save_manifest(article_id, references)
        return references

    async def _process_single_article(
        self,
        entry: SitemapEntry,
        *,
        registry: ArticleRegistry,
        semaphore: asyncio.Semaphore,
    ) -> tuple[str, str, list[ArticleChunk], str]:
        """Returns (outcome, url, chunks_to_index, detail)."""
        url = entry.url
        async with semaphore:
            if not await self.scraper.can_fetch(url):
                return "skipped_robots", url, [], "disallowed_by_robots"

            try:
                resource = await self.scraper.fetch_resource(url)
                content_hash = compute_content_hash(resource.content)
                article_id = compute_article_id(url)
                existing = registry.get_by_url(url)

                if (
                    existing is not None
                    and not existing.is_deleted
                    and existing.content_hash == content_hash
                    and self._processed_path(article_id).exists()
                    and self._chunks_path(article_id).exists()
                ):
                    existing_doc = ArticleChunksDocument.model_validate(
                        json.loads(self._chunks_path(article_id).read_text(encoding="utf-8"))
                    )
                    return "skipped_unchanged", url, existing_doc.chunks, article_id

                extracted = self.parser.parse(resource.content, source_url=url)
                effective_lastmod = (
                    entry.lastmod
                    or extracted.html_last_modified
                    or _parse_datetime(resource.last_modified)
                )
                status, record = registry.upsert_fetched_article(
                    source_url=url,
                    content_hash=content_hash,
                    last_modified=effective_lastmod,
                    raw_path_resolver=lambda aid, ver: self._relative_to_data(
                        self.scraper.build_raw_path(aid, ver)
                    ),
                )
                if status in ("new", "updated", "restored"):
                    self.scraper.save_raw(record.article_id, record.version, resource.content)

                image_refs = await self._process_images(
                    article_id=article_id,
                    source_url=url,
                    extracted_images=extracted.images,
                )

                processed_file = self._processed_path(article_id)
                processed_file.parent.mkdir(parents=True, exist_ok=True)
                processed_article = ProcessedArticle(
                    article_id=article_id,
                    source_url=url,
                    title=extracted.title,
                    main_text=extracted.main_text,
                    headings=extracted.headings,
                    paragraphs=extracted.paragraphs,
                    lists=extracted.lists,
                    code_blocks=extracted.code_blocks,
                    images=image_refs,
                    last_modified=effective_lastmod,
                    content_hash=content_hash,
                    version=record.version,
                    raw_path=record.raw_path,
                    processed_path=self._relative_to_data(processed_file),
                    extracted_at=_utc_now(),
                )
                processed_file.write_text(processed_article.model_dump_json(indent=2), encoding="utf-8")

                chunks_doc = self.chunker.chunk_article(processed_article)
                chunks_file = self._chunks_path(article_id)
                chunks_file.parent.mkdir(parents=True, exist_ok=True)
                chunks_file.write_text(chunks_doc.model_dump_json(indent=2), encoding="utf-8")

                outcome = "updated" if status == "updated" else "newly_scraped"
                return outcome, url, chunks_doc.chunks, article_id
            except RobotsBlockedError as exc:
                return "skipped_robots", url, [], str(exc)
            except Exception as exc:  # noqa: BLE001
                logger.error("Failed processing %s: %s", url, exc)
                return "failed", url, [], str(exc)

    def _write_report(self, result: FullIngestionResult) -> Path:
        reports_dir = self.settings.sync_dir / "reports"
        reports_dir.mkdir(parents=True, exist_ok=True)
        report_file = reports_dir / f"full_ingestion_{result.run_id}.json"
        report_file.write_text(result.model_dump_json(indent=2), encoding="utf-8")
        return report_file

    async def run(self, *, resume_run_id: str | None = None) -> FullIngestionResult:
        if self.config.refresh_sitemap:
            discovery_service = SitemapDiscoveryService(
                SitemapDiscoveryConfig(
                    user_agent=self.config.user_agent,
                    timeout_seconds=self.config.timeout_seconds,
                    request_delay_seconds=self.config.request_delay_seconds,
                    respect_robots_txt=self.config.respect_robots_txt,
                    max_retries=self.config.max_retries,
                    retry_base_delay_seconds=self.config.retry_base_delay_seconds,
                    output_path=self.config.discovered_urls_path,
                ),
                transport=self.transport,
            )
            discovered = await discovery_service.discover(self.config.sitemap_url, save_output=True)
        else:
            if not self.config.discovered_urls_path.exists():
                raise FileNotFoundError(
                    f"Discovered URLs file not found: {self.config.discovered_urls_path}"
                )
            discovered = DiscoveredUrlsDocument.model_validate(
                json.loads(self.config.discovered_urls_path.read_text(encoding="utf-8"))
            )

        pattern = re.compile(self.config.article_url_pattern, re.IGNORECASE)
        valid_entries = [e for e in discovered.urls if is_valid_article_url(e.url, pattern)]
        excluded_count = len(discovered.urls) - len(valid_entries)
        entry_map = {e.url: e for e in valid_entries}

        registry = ArticleRegistry(self.settings.sync_dir)
        embedding_state = self.embedding_checkpoints.load()

        already_processed_count = 0
        if resume_run_id:
            checkpoint = self.checkpoint_store.load(resume_run_id)
            already_done = set(checkpoint.processed_urls)
            pending_urls = [
                u for u in checkpoint.discovered_urls if u not in already_done and u in entry_map
            ]
            already_processed_count = len(already_done)
            checkpoint.failed_urls = {}
            checkpoint.status = "running"
            self.checkpoint_store.save(checkpoint)
        else:
            pending_entries: list[SitemapEntry] = []
            for entry in valid_entries:
                if not self.config.verify_content_changes and self._is_already_scraped_and_indexed(
                    entry,
                    registry=registry,
                    embedding_state=embedding_state,
                ):
                    already_processed_count += 1
                    continue
                pending_entries.append(entry)

            if self.config.max_articles is not None:
                pending_entries = pending_entries[: self.config.max_articles]

            pending_urls = [e.url for e in pending_entries]
            checkpoint = self.checkpoint_store.create(
                sitemap_source=str(self.config.discovered_urls_path),
                sitemap_version=1,
                batch_size=self.config.batch_size,
                discovered_urls=pending_urls,
            )

        logger.info(
            "Full ingestion run %s: discovered=%d valid=%d excluded=%d already_processed=%d pending=%d batch_size=%d",
            checkpoint.run_id,
            len(discovered.urls),
            len(valid_entries),
            excluded_count,
            already_processed_count,
            len(pending_urls),
            self.config.batch_size,
        )

        newly_scraped_count = 0
        updated_count = 0
        skipped_unchanged_count = 0
        skipped_robots_urls: dict[str, str] = {}
        chunks_generated_count = 0
        indexed_chunks_count = 0

        indexer = VectorIndexer(
            embedding_provider=self.embedding_provider,
            vector_store=self.vector_store,
            checkpoint_store=self.embedding_checkpoints,
            batch_size=self.settings.embedding_batch_size,
        )
        semaphore = asyncio.Semaphore(max(1, self.config.max_concurrency))

        for start in range(0, len(pending_urls), self.config.batch_size):
            batch_urls = pending_urls[start : start + self.config.batch_size]
            logger.info(
                "Batch %d-%d of %d pending articles",
                start + 1,
                min(start + len(batch_urls), len(pending_urls)),
                len(pending_urls),
            )
            tasks = [
                self._process_single_article(
                    entry_map[url],
                    registry=registry,
                    semaphore=semaphore,
                )
                for url in batch_urls
            ]
            batch_results = await asyncio.gather(*tasks)

            batch_chunks: list[ArticleChunk] = []
            for outcome, url, chunks, detail in batch_results:
                if outcome == "newly_scraped":
                    newly_scraped_count += 1
                    chunks_generated_count += len(chunks)
                    batch_chunks.extend(chunks)
                    if url not in checkpoint.processed_urls:
                        checkpoint.processed_urls.append(url)
                    checkpoint.failed_urls.pop(url, None)
                elif outcome == "updated":
                    updated_count += 1
                    chunks_generated_count += len(chunks)
                    batch_chunks.extend(chunks)
                    if url not in checkpoint.processed_urls:
                        checkpoint.processed_urls.append(url)
                    checkpoint.failed_urls.pop(url, None)
                elif outcome == "skipped_unchanged":
                    skipped_unchanged_count += 1
                    # Ensure chunks are indexed if missing from ChromaDB
                    batch_chunks.extend(chunks)
                    if url not in checkpoint.processed_urls:
                        checkpoint.processed_urls.append(url)
                    checkpoint.failed_urls.pop(url, None)
                elif outcome == "skipped_robots":
                    skipped_robots_urls[url] = detail
                    if url not in checkpoint.processed_urls:
                        checkpoint.processed_urls.append(url)
                    checkpoint.failed_urls.pop(url, None)
                else:
                    checkpoint.failed_urls[url] = detail

            if batch_chunks:
                idx_res = indexer.index_chunks(batch_chunks)
                indexed_chunks_count += idx_res.indexed_in_run
                for chunk_id, err in idx_res.failed_chunks.items():
                    logger.error("Chunk embedding failed for %s: %s", chunk_id, err)

            checkpoint.next_index = len(checkpoint.processed_urls)
            checkpoint.status = "partial" if checkpoint.failed_urls else "running"
            registry.save()
            self.checkpoint_store.save(checkpoint)

        final_status: Literal["completed", "partial"] = (
            "partial" if checkpoint.failed_urls else "completed"
        )
        checkpoint.status = final_status
        self.checkpoint_store.save(checkpoint)

        result = FullIngestionResult(
            run_id=checkpoint.run_id,
            status=final_status,
            batch_size=self.config.batch_size,
            discovered_count=len(discovered.urls),
            valid_article_count=len(valid_entries),
            excluded_non_article_count=excluded_count,
            already_processed_count=already_processed_count,
            newly_scraped_count=newly_scraped_count,
            updated_count=updated_count,
            skipped_unchanged_count=skipped_unchanged_count,
            skipped_robots_count=len(skipped_robots_urls),
            chunks_generated_count=chunks_generated_count,
            indexed_chunks_count=indexed_chunks_count,
            failed_count=len(checkpoint.failed_urls),
            collection_count=self.vector_store.count(),
            failed_urls=checkpoint.failed_urls,
            skipped_urls=skipped_robots_urls,
        )
        report_path = self._write_report(result)
        result.report_path = str(report_path)
        logger.info(
            "Full ingestion %s [%s]: newly_scraped=%d updated=%d already_processed=%d skipped_unchanged=%d skipped_robots=%d indexed_chunks=%d failed=%d collection_count=%d",
            result.run_id,
            result.status,
            result.newly_scraped_count,
            result.updated_count,
            result.already_processed_count,
            result.skipped_unchanged_count,
            result.skipped_robots_count,
            result.indexed_chunks_count,
            result.failed_count,
            result.collection_count,
        )
        return result


async def _run_cli(args: argparse.Namespace) -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    config = FullIngestionConfig(
        discovered_urls_path=Path(args.input),
        batch_size=args.batch_size,
        max_articles=args.max_articles,
        max_concurrency=args.concurrency,
        request_delay_seconds=args.delay,
        timeout_seconds=args.timeout,
        download_images=not args.no_images,
        verify_content_changes=args.verify_changes,
        refresh_sitemap=args.refresh_sitemap,
    )
    pipeline = FullIngestionPipeline(settings, config=config)
    result = await pipeline.run(resume_run_id=args.resume)
    print(result.model_dump_json(indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run resumable full Knowledge Brain ingestion in configurable batches."
    )
    parser.add_argument(
        "--input",
        default=str(settings.sync_dir / "discovered_urls.json"),
        help="Path to discovered_urls.json.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=settings.full_ingestion_batch_size,
        help="Articles per checkpointed batch (default: 25).",
    )
    parser.add_argument(
        "--max-articles",
        type=int,
        default=None,
        help="Optional cap on pending articles to process in this run.",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=settings.ingestion_max_concurrency,
        help="Maximum concurrent HTTP requests.",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=settings.ingestion_request_delay_seconds,
        help="Politeness delay in seconds between requests per host.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=settings.ingestion_timeout_seconds,
        help="HTTP request timeout in seconds.",
    )
    parser.add_argument(
        "--resume",
        default=None,
        help="Existing checkpoint run_id to resume.",
    )
    parser.add_argument(
        "--verify-changes",
        action="store_true",
        help="Re-fetch already indexed articles to verify content_hash changes.",
    )
    parser.add_argument(
        "--refresh-sitemap",
        action="store_true",
        help="Re-run sitemap discovery before starting ingestion.",
    )
    parser.add_argument(
        "--no-images",
        action="store_true",
        help="Extract image metadata without downloading image binaries.",
    )
    args = parser.parse_args()
    asyncio.run(_run_cli(args))


if __name__ == "__main__":
    main()
