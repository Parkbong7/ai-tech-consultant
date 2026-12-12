from fastapi import APIRouter, HTTPException

from app.core.config import settings
from app.ingestion.checkpoint import CheckpointStore
from app.ingestion.diff_detector import ArticleRegistry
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
