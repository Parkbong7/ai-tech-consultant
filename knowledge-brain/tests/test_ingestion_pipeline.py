import asyncio
import shutil
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.ingestion.checkpoint import CheckpointStore
from app.ingestion.diff_detector import ArticleRegistry
from app.ingestion.retry import RetryConfig
from app.ingestion.sync_pipeline import IngestionPipeline
from app.main import app


def _make_settings(tmp_path: Path) -> Settings:
    data_dir = tmp_path / "data"
    samples_src = Path(__file__).resolve().parents[2] / "data" / "samples"
    shutil.copytree(samples_src, data_dir / "samples")
    return Settings(
        data_dir=data_dir,
        ingestion_batch_size=2,
        ingestion_max_retries=3,
        ingestion_retry_base_delay_seconds=0.0,
    )


def test_sample_sitemap_and_five_articles_incremental_and_deletion(tmp_path: Path) -> None:
    test_settings = _make_settings(tmp_path)
    pipeline = IngestionPipeline(test_settings)

    # 1. Initial discovery & ingestion of 5 sample articles
    first_run = asyncio.run(pipeline.run())
    assert first_run.status == "completed"
    assert first_run.sitemap_version == 1
    assert first_run.sitemap_changed is True
    assert first_run.total_discovered == 5
    assert len(first_run.new_articles) == 5
    assert first_run.deleted_articles == []

    registry = ArticleRegistry(test_settings.sync_dir)
    articles = registry.list_articles()
    assert len(articles) == 5
    for article in articles:
        assert article.version == 1
        assert article.is_deleted is False
        assert article.deleted_at is None
        assert article.raw_path is not None
        assert (test_settings.data_dir / article.raw_path).exists()

    # 2. Second run with no changes -> all unchanged, sitemap version stays 1
    second_run = asyncio.run(pipeline.run())
    assert second_run.sitemap_version == 1
    assert second_run.sitemap_changed is False
    assert len(second_run.unchanged_articles) == 5
    assert second_run.new_articles == []
    assert second_run.updated_articles == []

    # 3. Modify 1 article and remove 1 article from sitemap -> incremental update + tombstone
    article_1 = test_settings.data_dir / "samples" / "articles" / "article-1-api-gateway.html"
    article_1.write_text("<html><body><h1>API Gateway v2</h1></body></html>", encoding="utf-8")

    sitemap_file = test_settings.default_sample_sitemap
    sitemap_xml = sitemap_file.read_text(encoding="utf-8")
    removed_block = (
        "  <url>\n"
        "    <loc>articles/article-5-security-zero-trust.html</loc>\n"
        "    <lastmod>2026-12-05T16:20:00Z</lastmod>\n"
        "  </url>\n"
    )
    assert removed_block in sitemap_xml
    sitemap_file.write_text(sitemap_xml.replace(removed_block, ""), encoding="utf-8")

    third_run = asyncio.run(pipeline.run())
    assert third_run.sitemap_version == 2
    assert third_run.sitemap_changed is True
    assert len(third_run.updated_articles) == 1
    assert len(third_run.unchanged_articles) == 3
    assert len(third_run.deleted_articles) == 1

    updated_registry = ArticleRegistry(test_settings.sync_dir)
    updated_article = updated_registry.get_by_url(str(article_1.resolve()))
    assert updated_article is not None
    assert updated_article.version == 2
    assert updated_article.is_deleted is False
    assert (test_settings.data_dir / updated_article.raw_path).exists()

    article_5 = test_settings.data_dir / "samples" / "articles" / "article-5-security-zero-trust.html"
    deleted_article = updated_registry.get_by_url(str(article_5.resolve()))
    assert deleted_article is not None
    assert deleted_article.is_deleted is True
    assert deleted_article.deleted_at is not None
    assert deleted_article.version == 2

    # 4. Restore removed article in sitemap -> restored with version 3
    sitemap_file.write_text(sitemap_xml, encoding="utf-8")
    fourth_run = asyncio.run(pipeline.run())
    assert fourth_run.sitemap_version == 3
    assert len(fourth_run.restored_articles) == 1

    restored_registry = ArticleRegistry(test_settings.sync_dir)
    restored_article = restored_registry.get_by_url(str(article_5.resolve()))
    assert restored_article is not None
    assert restored_article.is_deleted is False
    assert restored_article.deleted_at is None
    assert restored_article.version == 3


def test_http_sitemapindex_retries_and_resumable_checkpoint(tmp_path: Path) -> None:
    test_settings = _make_settings(tmp_path)
    attempts: dict[str, int] = {}
    fail_article_2_permanently = True

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        attempts[url] = attempts.get(url, 0) + 1

        if url == "https://docs.example.test/sitemap-index.xml":
            xml = """<?xml version="1.0" encoding="UTF-8"?>
            <sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
              <sitemap><loc>https://docs.example.test/sitemap-articles.xml</loc></sitemap>
            </sitemapindex>"""
            return httpx.Response(200, text=xml)

        if url == "https://docs.example.test/sitemap-articles.xml":
            xml = """<?xml version="1.0" encoding="UTF-8"?>
            <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
              <url><loc>https://docs.example.test/a1</loc><lastmod>2026-12-01T00:00:00Z</lastmod></url>
              <url><loc>https://docs.example.test/a2</loc><lastmod>2026-12-02T00:00:00Z</lastmod></url>
              <url><loc>https://docs.example.test/a3</loc><lastmod>2026-12-03T00:00:00Z</lastmod></url>
            </urlset>"""
            return httpx.Response(200, text=xml)

        # Transient 503 on first attempt for a1 -> succeeds on retry
        if url == "https://docs.example.test/a1" and attempts[url] == 1:
            return httpx.Response(503, text="Service Unavailable")

        # Persistent failure on a2 during initial run -> triggers partial checkpoint
        if url == "https://docs.example.test/a2" and fail_article_2_permanently:
            return httpx.Response(503, text="Upstream Down")

        return httpx.Response(200, text=f"<html><body><h1>{url}</h1></body></html>")

    transport = httpx.MockTransport(handler)
    pipeline = IngestionPipeline(
        test_settings,
        transport=transport,
        retry_config=RetryConfig(max_attempts=2, base_delay_seconds=0.0),
    )

    partial_run = asyncio.run(
        pipeline.run(
            sitemap_source="https://docs.example.test/sitemap-index.xml",
            batch_size=2,
        )
    )
    assert partial_run.status == "partial"
    assert partial_run.processed_in_run == 2
    assert "https://docs.example.test/a2" in partial_run.failed_urls
    assert attempts["https://docs.example.test/a1"] == 2  # retried once
    assert attempts["https://docs.example.test/a2"] == 2  # exhausted 2 attempts

    checkpoint = CheckpointStore(test_settings.sync_dir).load(partial_run.run_id)
    assert checkpoint.status == "partial"
    assert set(checkpoint.processed_urls) == {
        "https://docs.example.test/a1",
        "https://docs.example.test/a3",
    }

    # Resume after upstream recovers -> only a2 is fetched, a1 and a3 are skipped
    fail_article_2_permanently = False
    resumed_run = asyncio.run(pipeline.run(resume_run_id=partial_run.run_id, batch_size=2))
    assert resumed_run.status == "completed"
    assert resumed_run.processed_in_run == 1
    assert resumed_run.failed_urls == {}
    assert attempts["https://docs.example.test/a1"] == 2  # not re-fetched
    assert attempts["https://docs.example.test/a3"] == 1  # not re-fetched
    assert attempts["https://docs.example.test/a2"] == 3  # fetched once on resume


def test_fastapi_ingestion_endpoints(tmp_path: Path, monkeypatch) -> None:
    test_settings = _make_settings(tmp_path)
    monkeypatch.setattr("app.api.routes.ingestion.settings", test_settings)

    client = TestClient(app)
    health_res = client.get("/health")
    assert health_res.status_code == 200
    assert health_res.json()["service"] == "knowledge-brain"

    sync_res = client.post("/api/v1/ingestion/sync", json={"max_articles": 5, "batch_size": 2})
    assert sync_res.status_code == 200
    body = sync_res.json()
    assert body["status"] == "completed"
    assert len(body["new_articles"]) == 5

    articles_res = client.get("/api/v1/ingestion/articles")
    assert articles_res.status_code == 200
    assert len(articles_res.json()) == 5

    sitemaps_res = client.get("/api/v1/ingestion/sitemaps")
    assert sitemaps_res.status_code == 200
    assert len(sitemaps_res.json()) == 1

    cp_res = client.get(f"/api/v1/ingestion/checkpoints/{body['run_id']}")
    assert cp_res.status_code == 200
    assert cp_res.json()["status"] == "completed"

    # Repeat invocation is idempotent: no duplicate articles and zero unwanted churn
    repeat_res = client.post("/api/v1/ingestion/sync", json={"max_articles": 5, "batch_size": 2})
    assert repeat_res.status_code == 200
    repeat_body = repeat_res.json()
    assert repeat_body["status"] == "completed"
    assert repeat_body["sitemap_changed"] is False
    assert repeat_body["new_articles"] == []
    assert repeat_body["updated_articles"] == []
    assert len(repeat_body["unchanged_articles"]) == 5
    assert len(client.get("/api/v1/ingestion/articles").json()) == 5
