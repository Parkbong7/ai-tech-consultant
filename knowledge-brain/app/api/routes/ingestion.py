from fastapi import APIRouter, HTTPException

from app.core.config import settings
from app.ingestion.article_pipeline import (
    ArticleScrapeConfig,
    ArticleScrapeRequest,
    ArticleScrapeResult,
    ArticleScrapingPipeline,
)
from app.ingestion.checkpoint import CheckpointStore
from app.ingestion.diff_detector import ArticleRegistry
from app.ingestion.full_pipeline import (
    FullIngestionConfig,
    FullIngestionPipeline,
    FullIngestionRequest,
    FullIngestionResult,
)
from app.ingestion.sitemap_discovery import (
    SitemapDiscoveryConfig,
    SitemapDiscoveryError,
    SitemapDiscoveryService,
)
from app.ingestion.sitemap_tracker import SitemapTracker
from app.ingestion.sync_pipeline import IngestionPipeline
from app.schemas.article import ArticleVersionMetadata
from app.schemas.ingestion import (
    BatchCheckpoint,
    DiscoveredUrlsDocument,
    IngestionRunResult,
    SitemapVersionSnapshot,
    SyncRequest,
)

router = APIRouter(prefix="/api/v1/ingestion", tags=["ingestion"])


@router.post("/discover", response_model=DiscoveredUrlsDocument)
async def discover_sitemap_urls(sitemap_url: str | None = None) -> DiscoveredUrlsDocument:
    service = SitemapDiscoveryService(
        SitemapDiscoveryConfig(output_path=settings.sync_dir / "discovered_urls.json")
    )
    try:
        return await service.discover(sitemap_url, save_output=True)
    except SitemapDiscoveryError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/scrape", response_model=ArticleScrapeResult)
async def scrape_discovered_articles(payload: ArticleScrapeRequest | None = None) -> ArticleScrapeResult:
    request = payload or ArticleScrapeRequest()
    config = ArticleScrapeConfig(
        discovered_urls_path=settings.sync_dir / "discovered_urls.json",
        max_articles=request.max_articles,
        batch_size=request.batch_size or settings.ingestion_batch_size,
        max_concurrency=request.max_concurrency or settings.ingestion_max_concurrency,
        url_filter=request.url_filter,
        download_images=request.download_images,
    )
    pipeline = ArticleScrapingPipeline(settings, config=config)
    try:
        return await pipeline.run(resume_run_id=request.resume_run_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/full", response_model=FullIngestionResult)
async def run_full_ingestion(payload: FullIngestionRequest | None = None) -> FullIngestionResult:
    request = payload or FullIngestionRequest()
    config = FullIngestionConfig(
        discovered_urls_path=settings.sync_dir / "discovered_urls.json",
        article_url_pattern=settings.article_url_pattern,
        batch_size=request.batch_size,
        max_articles=request.max_articles,
        max_concurrency=request.max_concurrency or settings.ingestion_max_concurrency,
        verify_content_changes=request.verify_content_changes,
        refresh_sitemap=request.refresh_sitemap,
        download_images=request.download_images,
    )
    pipeline = FullIngestionPipeline(settings, config=config)
    try:
        return await pipeline.run(resume_run_id=request.resume_run_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/sync", response_model=IngestionRunResult)
async def run_ingestion_sync(payload: SyncRequest | None = None) -> IngestionRunResult:
    request = payload or SyncRequest()
    pipeline = IngestionPipeline(settings)
    try:
        return await pipeline.run(
            sitemap_source=request.sitemap_source,
            max_articles=request.max_articles,
            batch_size=request.batch_size,
            resume_run_id=request.resume_run_id,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/articles", response_model=list[ArticleVersionMetadata])
def list_articles(include_deleted: bool = True) -> list[ArticleVersionMetadata]:
    registry = ArticleRegistry(settings.sync_dir)
    return registry.list_articles(include_deleted=include_deleted)


@router.get("/sitemaps", response_model=list[SitemapVersionSnapshot])
def list_sitemap_versions() -> list[SitemapVersionSnapshot]:
    tracker = SitemapTracker(settings.sync_dir)
    return tracker.load_history()


@router.get("/checkpoints/{run_id}", response_model=BatchCheckpoint)
def get_checkpoint(run_id: str) -> BatchCheckpoint:
    store = CheckpointStore(settings.sync_dir)
    try:
        return store.load(run_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
