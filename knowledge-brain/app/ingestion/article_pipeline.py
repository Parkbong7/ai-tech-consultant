import argparse
import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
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
from app.processing.image_linker import ImageLinker, should_download_image
from app.processing.parser import ArticleHtmlParser, _parse_datetime
from app.processing.vision_processor import VisionProcessor
from app.schemas.article import ArticleImageReference, ProcessedArticle
from app.schemas.ingestion import DiscoveredUrlsDocument, SitemapEntry

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class ArticleScrapeConfig:
    discovered_urls_path: Path = settings.sync_dir / "discovered_urls.json"
    max_articles: int | None = settings.ingestion_default_max_articles
    batch_size: int = settings.ingestion_batch_size
    max_concurrency: int = settings.ingestion_max_concurrency
    url_filter: str | None = "/support/solutions/articles/"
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


class ArticleScrapeRequest(BaseModel):
    max_articles: int | None = Field(default=10, ge=1)
    batch_size: int | None = Field(default=None, ge=1)
    max_concurrency: int | None = Field(default=None, ge=1)
    url_filter: str | None = "/support/solutions/articles/"
    resume_run_id: str | None = None
    download_images: bool = True


class ArticleScrapeResult(BaseModel):
    run_id: str
    status: Literal["running", "completed", "partial"]
    total_targeted: int
    succeeded_count: int
    skipped_count: int
    failed_count: int
    succeeded_articles: list[str] = Field(default_factory=list)
    skipped_urls: dict[str, str] = Field(default_factory=dict)
    failed_urls: dict[str, str] = Field(default_factory=dict)


class ArticleScrapingPipeline:
    """Resumable async pipeline reading discovered_urls.json and extracting structured articles."""

    def __init__(
        self,
        app_settings: Settings = settings,
        *,
        config: ArticleScrapeConfig | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = app_settings
        self.config = config or ArticleScrapeConfig(
            discovered_urls_path=app_settings.sync_dir / "discovered_urls.json",
            max_articles=app_settings.ingestion_default_max_articles,
            batch_size=app_settings.ingestion_batch_size,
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
        self.checkpoint_store = CheckpointStore(app_settings.sync_dir)

    def _load_discovered(self) -> DiscoveredUrlsDocument:
        path = self.config.discovered_urls_path
        if not path.exists():
            raise FileNotFoundError(f"Discovered URLs file not found: {path}")
        return DiscoveredUrlsDocument.model_validate(json.loads(path.read_text(encoding="utf-8")))

    def _processed_path(self, article_id: str) -> Path:
        return self.settings.processed_dir / f"{article_id}.json"

    def _relative_to_data(self, path: Path) -> str:
        if path.is_relative_to(self.settings.data_dir):
            return str(path.relative_to(self.settings.data_dir)).replace("\\", "/")
        return str(path)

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
            except Exception as exc:  # noqa: BLE001 - image failure should not abort article extraction
                logger.warning("Image download failed for %s (%s): %s", source_url, ref.image_url, exc)
                references.append(ref.model_copy(update={"skipped_reason": f"download_error:{exc}"}))

        if references:
            self.image_linker.save_manifest(article_id, references)
        return references

    async def _scrape_single(
        self,
        entry: SitemapEntry,
        *,
        registry: ArticleRegistry,
        semaphore: asyncio.Semaphore,
    ) -> tuple[str, str, str]:
        """Returns (outcome: succeeded|skipped|failed, article_id_or_url, detail)."""
        url = entry.url
        async with semaphore:
            if not await self.scraper.can_fetch(url):
                logger.warning("Skipped (robots.txt): %s", url)
                return "skipped", url, "disallowed_by_robots"

            try:
                resource = await self.scraper.fetch_resource(url)
                extracted = self.parser.parse(resource.content, source_url=url)
                effective_lastmod = (
                    entry.lastmod
                    or extracted.html_last_modified
                    or _parse_datetime(resource.last_modified)
                )
                content_hash = compute_content_hash(resource.content)
                article_id = compute_article_id(url)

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
                logger.info(
                    "Scraped article %s (%s) [images=%d, downloaded=%d]",
                    article_id,
                    url,
                    len(image_refs),
                    sum(1 for i in image_refs if i.downloaded),
                )
                return "succeeded", article_id, url
            except RobotsBlockedError as exc:
                logger.warning("Skipped (robots.txt): %s", url)
                return "skipped", url, str(exc)
            except Exception as exc:  # noqa: BLE001 - record per-article failure for checkpoint resume
                logger.error("Failed article %s: %s", url, exc)
                return "failed", url, str(exc)

    async def run(self, *, resume_run_id: str | None = None) -> ArticleScrapeResult:
        discovered = self._load_discovered()
        entry_map = {entry.url: entry for entry in discovered.urls}
        registry = ArticleRegistry(self.settings.sync_dir)

        if resume_run_id:
            checkpoint = self.checkpoint_store.load(resume_run_id)
            already_done = set(checkpoint.processed_urls)
            pending_urls = [u for u in checkpoint.discovered_urls if u not in already_done]
            checkpoint.failed_urls = {}
            checkpoint.status = "running"
            self.checkpoint_store.save(checkpoint)
            logger.info("Resuming scrape run %s (%d pending URLs)", resume_run_id, len(pending_urls))
        else:
            candidates = discovered.urls
            if self.config.url_filter:
                candidates = [e for e in candidates if self.config.url_filter in e.url]
            if self.config.max_articles is not None:
                candidates = candidates[: self.config.max_articles]
            pending_urls = [e.url for e in candidates]
            checkpoint = self.checkpoint_store.create(
                sitemap_source=str(self.config.discovered_urls_path),
                sitemap_version=1,
                batch_size=self.config.batch_size,
                discovered_urls=pending_urls,
            )
            logger.info(
                "Starting scrape run %s for %d articles (batch_size=%d, concurrency=%d)",
                checkpoint.run_id,
                len(pending_urls),
                self.config.batch_size,
                self.config.max_concurrency,
            )

        succeeded_articles: list[str] = []
        skipped_urls: dict[str, str] = {}
        semaphore = asyncio.Semaphore(max(1, self.config.max_concurrency))

        for start in range(0, len(pending_urls), self.config.batch_size):
            batch_urls = pending_urls[start : start + self.config.batch_size]
            logger.info(
                "Processing batch %d-%d of %d",
                start + 1,
                min(start + len(batch_urls), len(pending_urls)),
                len(pending_urls),
            )
            tasks = [
                self._scrape_single(
                    entry_map.get(url, SitemapEntry(url=url)),
                    registry=registry,
                    semaphore=semaphore,
                )
                for url in batch_urls
            ]
            results = await asyncio.gather(*tasks)

            for outcome, identifier, detail in results:
                if outcome == "succeeded":
                    url = detail
                    succeeded_articles.append(identifier)
                    if url not in checkpoint.processed_urls:
                        checkpoint.processed_urls.append(url)
                    checkpoint.failed_urls.pop(url, None)
                elif outcome == "skipped":
                    url = identifier
                    skipped_urls[url] = detail
                    if url not in checkpoint.processed_urls:
                        checkpoint.processed_urls.append(url)
                    checkpoint.failed_urls.pop(url, None)
                else:
                    url = identifier
                    checkpoint.failed_urls[url] = detail

            checkpoint.next_index = len(checkpoint.processed_urls)
            checkpoint.status = "partial" if checkpoint.failed_urls else "running"
            registry.save()
            self.checkpoint_store.save(checkpoint)

        checkpoint.status = "partial" if checkpoint.failed_urls else "completed"
        self.checkpoint_store.save(checkpoint)

        logger.info(
            "Scrape run %s finished [%s]: succeeded=%d, skipped=%d, failed=%d",
            checkpoint.run_id,
            checkpoint.status,
            len(succeeded_articles),
            len(skipped_urls),
            len(checkpoint.failed_urls),
        )
        return ArticleScrapeResult(
            run_id=checkpoint.run_id,
            status=checkpoint.status,
            total_targeted=len(checkpoint.discovered_urls),
            succeeded_count=len(succeeded_articles),
            skipped_count=len(skipped_urls),
            failed_count=len(checkpoint.failed_urls),
            succeeded_articles=succeeded_articles,
            skipped_urls=skipped_urls,
            failed_urls=checkpoint.failed_urls,
        )


async def _run_cli(args: argparse.Namespace) -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    config = ArticleScrapeConfig(
        discovered_urls_path=Path(args.input),
        max_articles=args.max_articles,
        batch_size=args.batch_size,
        max_concurrency=args.concurrency,
        url_filter=None if args.all_urls else args.url_filter,
        request_delay_seconds=args.delay,
        timeout_seconds=args.timeout,
        download_images=not args.no_images,
    )
    pipeline = ArticleScrapingPipeline(settings, config=config)
    result = await pipeline.run(resume_run_id=args.resume)
    print(result.model_dump_json(indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="Scrape discovered articles into data/processed/.")
    parser.add_argument(
        "--input",
        default=str(settings.sync_dir / "discovered_urls.json"),
        help="Path to discovered_urls.json.",
    )
    parser.add_argument(
        "--max-articles",
        type=int,
        default=settings.ingestion_default_max_articles,
        help="Maximum articles to scrape (default: 10).",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=settings.ingestion_batch_size,
        help="Batch size for checkpointed processing.",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=settings.ingestion_max_concurrency,
        help="Maximum concurrent HTTP requests.",
    )
    parser.add_argument(
        "--url-filter",
        default="/support/solutions/articles/",
        help="Substring filter to select article URLs.",
    )
    parser.add_argument(
        "--all-urls",
        action="store_true",
        help="Disable URL substring filtering.",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=settings.ingestion_request_delay_seconds,
        help="Delay in seconds between requests per host.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=settings.ingestion_timeout_seconds,
        help="HTTP timeout in seconds.",
    )
    parser.add_argument(
        "--resume",
        default=None,
        help="Existing checkpoint run_id to resume.",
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
