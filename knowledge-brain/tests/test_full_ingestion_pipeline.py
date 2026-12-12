import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path

import httpx

from app.core.config import Settings
from app.ingestion.checkpoint import CheckpointStore
from app.ingestion.diff_detector import compute_article_id
from app.ingestion.full_pipeline import FullIngestionConfig, FullIngestionPipeline
from app.providers.embeddings.mock import MockEmbeddingProvider
from app.retrieval.vector_store import ChromaVectorStore
from app.schemas.article import ProcessedArticle
from app.schemas.ingestion import DiscoveredUrlsDocument, SitemapEntry


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        embedding_provider="mock",
        chroma_collection_name="full_ingestion_test",
        full_ingestion_batch_size=2,
        ingestion_max_concurrency=2,
        ingestion_max_retries=2,
        ingestion_retry_base_delay_seconds=0.0,
        ingestion_request_delay_seconds=0.0,
        chunk_size=400,
        chunk_overlap=80,
    )


def _write_discovered(path: Path, entries: list[tuple[str, datetime]]) -> None:
    doc = DiscoveredUrlsDocument(
        root_sitemap_url="https://support.example.test/support/sitemap.xml",
        discovered_at=datetime.now(timezone.utc),
        user_agent="TestBot/1.0",
        total_urls=len(entries),
        urls=[
            SitemapEntry(
                url=url,
                lastmod=lastmod,
                source_sitemap="https://support.example.test/support/sitemap.xml",
            )
            for url, lastmod in entries
        ],
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(doc.model_dump_json(indent=2), encoding="utf-8")


def test_filtering_batching_dedup_and_incremental_update(tmp_path: Path) -> None:
    test_settings = _make_settings(tmp_path)
    discovered_path = test_settings.sync_dir / "discovered_urls.json"
    ts1 = datetime(2026, 12, 1, tzinfo=timezone.utc)

    a1 = "https://support.example.test/support/solutions/articles/1001-first-article"
    a2 = "https://support.example.test/support/solutions/articles/1002-second-article"
    a3 = "https://support.example.test/support/solutions/articles/1003-third-article"
    non_articles = [
        "https://support.example.test/support/home",
        "https://support.example.test/support/solutions",
        "https://support.example.test/support/solutions/12000001358",
        "https://support.example.test/support/solutions/folders/5000264973",
    ]
    _write_discovered(
        discovered_path,
        [(u, ts1) for u in [non_articles[0], a1, non_articles[1], a2, non_articles[2], a3, non_articles[3]]],
    )

    calls: dict[str, int] = {}
    a2_version = 1

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        calls[url] = calls.get(url, 0) + 1
        if url == "https://support.example.test/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        if url == a1:
            return httpx.Response(
                200,
                text=(
                    "<html><body><article id='article-body'><h1>First Article</h1>"
                    "<p>Configure SMTP settings and MX records.</p>"
                    "<img src='/assets/mail.png' alt='Mail setup' /></article></body></html>"
                ),
            )
        if url == a2:
            body = (
                "Initial CSS instructions."
                if a2_version == 1
                else "Updated CSS instructions with brand-new variables and live preview details."
            )
            return httpx.Response(
                200,
                text=f"<html><body><article id='article-body'><h1>Second Article</h1><p>{body}</p></article></body></html>",
            )
        if url == a3:
            return httpx.Response(
                200,
                text="<html><body><article id='article-body'><h1>Third Article</h1><p>CSV import steps.</p></article></body></html>",
            )
        if url == "https://support.example.test/assets/mail.png":
            return httpx.Response(200, content=b"\x89PNG\r\n\x1a\nimg", headers={"Content-Type": "image/png"})
        return httpx.Response(404)

    pipeline = FullIngestionPipeline(
        test_settings,
        config=FullIngestionConfig(
            discovered_urls_path=discovered_path,
            batch_size=2,
            max_concurrency=2,
            request_delay_seconds=0.0,
            retry_base_delay_seconds=0.0,
        ),
        transport=httpx.MockTransport(handler),
        embedding_provider=MockEmbeddingProvider(dimension=384),
    )

    # 1. Initial run: 4 non-articles excluded, 3 valid articles scraped across 2 batches (2 + 1)
    first = asyncio.run(pipeline.run())
    assert first.status == "completed"
    assert first.discovered_count == 7
    assert first.valid_article_count == 3
    assert first.excluded_non_article_count == 4
    assert first.newly_scraped_count == 3
    assert first.failed_count == 0
    assert first.indexed_chunks_count == 3
    assert first.collection_count == 3
    for excluded in non_articles:
        assert excluded not in calls

    # Verify processed JSON + image linkage
    a1_id = compute_article_id(a1)
    processed_a1 = ProcessedArticle.model_validate(
        json.loads((test_settings.processed_dir / f"{a1_id}.json").read_text(encoding="utf-8"))
    )
    assert processed_a1.title == "First Article"
    assert processed_a1.images[0].downloaded is True
    assert processed_a1.images[0].article_id == a1_id

    # 2. Second run with unchanged sitemap -> all 3 skipped as already_processed, zero HTTP fetches, zero duplicates
    calls.clear()
    second = asyncio.run(pipeline.run())
    assert second.already_processed_count == 3
    assert second.newly_scraped_count == 0
    assert second.indexed_chunks_count == 0
    assert second.collection_count == 3
    assert calls == {}

    # 3. Update lastmod & content of a2 -> only a2 is re-scraped, updated to version 2, zero duplicate chunks
    a2_version = 2
    ts2 = datetime(2026, 12, 5, tzinfo=timezone.utc)
    _write_discovered(discovered_path, [(a1, ts1), (a2, ts2), (a3, ts1)])

    third = asyncio.run(pipeline.run())
    assert third.already_processed_count == 2
    assert third.updated_count == 1
    assert third.collection_count == 3
    assert calls[a2] == 1
    assert a1 not in calls
    assert a3 not in calls

    a2_id = compute_article_id(a2)
    updated_a2 = ProcessedArticle.model_validate(
        json.loads((test_settings.processed_dir / f"{a2_id}.json").read_text(encoding="utf-8"))
    )
    assert updated_a2.version == 2
    assert "Updated CSS instructions" in updated_a2.main_text


def test_retries_checkpoint_resume_and_robots_skip(tmp_path: Path) -> None:
    test_settings = _make_settings(tmp_path)
    discovered_path = test_settings.sync_dir / "discovered_urls.json"
    ts = datetime(2026, 12, 1, tzinfo=timezone.utc)

    a1 = "https://support.example.test/support/solutions/articles/2001-retry-ok"
    a2 = "https://support.example.test/support/solutions/articles/2002-flaky"
    a3 = "https://support.example.test/support/solutions/articles/2003-blocked"
    _write_discovered(discovered_path, [(a1, ts), (a2, ts), (a3, ts)])

    calls: dict[str, int] = {}
    fail_a2 = True

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        calls[url] = calls.get(url, 0) + 1
        if url == "https://support.example.test/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /support/solutions/articles/2003-blocked\n")
        if url == a1:
            if calls[url] == 1:
                return httpx.Response(503, text="Temporary glitch")
            return httpx.Response(
                200,
                text="<html><body><article id='article-body'><h1>Retry OK</h1><p>Recovered on retry.</p></article></body></html>",
            )
        if url == a2:
            if fail_a2:
                return httpx.Response(503, text="Upstream down")
            return httpx.Response(
                200,
                text="<html><body><article id='article-body'><h1>Flaky OK</h1><p>Recovered on resume.</p></article></body></html>",
            )
        return httpx.Response(404)

    pipeline = FullIngestionPipeline(
        test_settings,
        config=FullIngestionConfig(
            discovered_urls_path=discovered_path,
            batch_size=2,
            max_concurrency=2,
            max_retries=2,
            request_delay_seconds=0.0,
            retry_base_delay_seconds=0.0,
        ),
        transport=httpx.MockTransport(handler),
        embedding_provider=MockEmbeddingProvider(dimension=384),
    )

    first = asyncio.run(pipeline.run())
    assert first.status == "partial"
    assert first.newly_scraped_count == 1
    assert first.skipped_robots_count == 1
    assert first.failed_count == 1
    assert a2 in first.failed_urls
    assert a3 in first.skipped_urls
    assert calls[a1] == 2  # retried once and succeeded
    assert calls[a2] == 2  # exhausted 2 attempts
    assert a3 not in calls  # respected robots.txt
    assert first.report_path is not None and Path(first.report_path).exists()

    cp = CheckpointStore(test_settings.sync_dir).load(first.run_id)
    assert cp.status == "partial"
    assert set(cp.processed_urls) == {a1, a3}

    # Resume after a2 recovers: a1 and a3 are NOT repeated; a2 succeeds and gets indexed
    fail_a2 = False
    resumed = asyncio.run(pipeline.run(resume_run_id=first.run_id))
    assert resumed.status == "completed"
    assert resumed.newly_scraped_count == 1
    assert resumed.failed_count == 0
    assert resumed.collection_count == 2
    assert calls[a1] == 2  # not re-fetched
    assert calls[a2] == 3  # fetched once on resume
    assert a3 not in calls

    persisted_store = ChromaVectorStore(
        test_settings.vectordb_dir,
        collection_name="full_ingestion_test",
    )
    assert persisted_store.count() == 2
