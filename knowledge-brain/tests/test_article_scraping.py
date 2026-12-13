import asyncio
from datetime import datetime, timezone
import json
import logging
from pathlib import Path

import httpx
import pytest

from app.core.config import Settings
from app.ingestion.article_pipeline import ArticleScrapeConfig, ArticleScrapingPipeline
from app.ingestion.diff_detector import compute_article_id
from app.processing.parser import (
    ArticleExtractionError,
    ArticleHtmlParser,
    MissingContentError,
)
from app.schemas.article import ProcessedArticle
from app.schemas.ingestion import DiscoveredUrlsDocument, SitemapEntry


def _write_discovered_urls(path: Path, urls: list[str]) -> None:
    doc = DiscoveredUrlsDocument(
        root_sitemap_url="https://docs.example.test/sitemap.xml",
        discovered_at=datetime.now(timezone.utc),
        user_agent="TestBot/1.0",
        total_urls=len(urls),
        urls=[
            SitemapEntry(
                url=url,
                lastmod=datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc),
                source_sitemap="https://docs.example.test/sitemap.xml",
            )
            for url in urls
        ],
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(doc.model_dump_json(indent=2), encoding="utf-8")


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        ingestion_batch_size=2,
        ingestion_max_retries=3,
        ingestion_retry_base_delay_seconds=0.0,
        ingestion_request_delay_seconds=0.0,
        ingestion_max_concurrency=2,
    )


def test_successful_extraction_strips_chrome_and_links_images(tmp_path: Path) -> None:
    test_settings = _make_settings(tmp_path)
    discovered_path = test_settings.sync_dir / "discovered_urls.json"
    article_url = "https://docs.example.test/support/solutions/articles/101-guide"
    _write_discovered_urls(discovered_path, [article_url])

    sample_html = """<!DOCTYPE html>
    <html>
      <head><title>Ignored Suffix | Help Center</title></head>
      <body>
        <header class="site-header"><img src="/logo.png" alt="Site Logo" /></header>
        <nav class="navbar"><a href="/">Home Menu</a></nav>
        <aside class="sidebar">Related promo ad banner</aside>
        <section class="content">
          <h1>Mass Email Setup Guide</h1>
          <article id="article-body">
            <h2>Prerequisites</h2>
            <p>Configure your SMTP sender domain before launching a campaign.</p>
            <ul>
              <li>Verify SPF record</li>
              <li>Verify DKIM signature</li>
            </ul>
            <pre>curl -X POST https://api.example.test/v1/send</pre>
            <figure>
              <img src="/helpdesk/attachments/campaign-screen.png" alt="Campaign Settings Screenshot" />
              <figcaption>Email campaign configuration panel.</figcaption>
            </figure>
            <img src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==" alt="inline" />
            <img src="/assets/icon.svg" alt="decorative icon" />
          </article>
          <p id="voting-container" class="article-vote">Was this helpful?</p>
          <div id="related_articles">Related links</div>
        </section>
        <footer>Copyright 2026</footer>
      </body>
    </html>"""

    png_bytes = b"\x89PNG\r\n\x1a\nfake-png-content"

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://docs.example.test/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /helpdesk/attachments\nDisallow: /helpdesk/\n")
        if url == article_url:
            return httpx.Response(200, text=sample_html, headers={"Content-Type": "text/html"})
        if url == "https://docs.example.test/helpdesk/attachments/campaign-screen.png":
            return httpx.Response(200, content=png_bytes, headers={"Content-Type": "image/png"})
        return httpx.Response(404)

    pipeline = ArticleScrapingPipeline(
        test_settings,
        config=ArticleScrapeConfig(
            discovered_urls_path=discovered_path,
            max_articles=10,
            batch_size=2,
            max_concurrency=2,
            request_delay_seconds=0.0,
            retry_base_delay_seconds=0.0,
        ),
        transport=httpx.MockTransport(handler),
    )

    result = asyncio.run(pipeline.run())
    assert result.status == "completed"
    assert result.succeeded_count == 1
    assert result.skipped_count == 0
    assert result.failed_count == 0

    article_id = compute_article_id(article_url)
    processed_file = test_settings.processed_dir / f"{article_id}.json"
    assert processed_file.exists()

    article = ProcessedArticle.model_validate(json.loads(processed_file.read_text(encoding="utf-8")))
    assert article.title == "Mass Email Setup Guide"
    assert "Home Menu" not in article.main_text
    assert "Copyright 2026" not in article.main_text
    assert "Was this helpful?" not in article.main_text
    assert "Related links" not in article.main_text
    assert "Configure your SMTP sender domain" in article.main_text
    assert [h.text for h in article.headings] == ["Prerequisites"]
    assert article.paragraphs == ["Configure your SMTP sender domain before launching a campaign."]
    assert article.lists[0].items == ["Verify SPF record", "Verify DKIM signature"]
    assert article.code_blocks == ["curl -X POST https://api.example.test/v1/send"]

    # Site logo excluded; only article-body images recorded; only raster PNG downloaded
    assert len(article.images) == 3
    downloaded_imgs = [img for img in article.images if img.downloaded]
    assert len(downloaded_imgs) == 1
    img_ref = downloaded_imgs[0]
    assert img_ref.article_id == article_id
    assert img_ref.source_url == article_url
    assert img_ref.alt_text == "Campaign Settings Screenshot"
    assert img_ref.caption == "Email campaign configuration panel."
    assert img_ref.local_path is not None
    assert (test_settings.data_dir / img_ref.local_path).read_bytes() == png_bytes
    assert (test_settings.images_dir / article_id / "manifest.json").exists()

    skipped_reasons = {img.skipped_reason for img in article.images if not img.downloaded}
    assert skipped_reasons == {"data_uri", "icon_or_vector"}


def test_missing_content_and_malformed_html_handling() -> None:
    parser = ArticleHtmlParser()

    # Recoverable malformed HTML (unclosed tags) still extracts content
    recoverable = b"<html><body><article><h1>Broken Tags</h1><p>Still readable content<div>Unclosed div"
    parsed = parser.parse(recoverable, source_url="https://docs.example.test/broken")
    assert "Still readable content" in parsed.main_text
    assert parsed.title == "Broken Tags"

    # Page with only nav/footer noise yields MissingContentError
    chrome_only = b"<html><body><nav>Menu</nav><footer>Footer</footer></body></html>"
    with pytest.raises(MissingContentError):
        parser.parse(chrome_only, source_url="https://docs.example.test/empty")

    # Non-HTML garbage yields ArticleExtractionError
    with pytest.raises(ArticleExtractionError):
        parser.parse(b"not html at all", source_url="https://docs.example.test/plain")


def test_retries_resumable_checkpoint_and_robots_skip(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    test_settings = _make_settings(tmp_path)
    discovered_path = test_settings.sync_dir / "discovered_urls.json"

    u1 = "https://docs.example.test/support/solutions/articles/1-ok"
    u2 = "https://docs.example.test/support/solutions/articles/2-flaky"
    u3 = "https://docs.example.test/support/solutions/articles/3-empty"
    u4 = "https://docs.example.test/support/tickets/private-blocked"
    _write_discovered_urls(discovered_path, [u1, u2, u3, u4])

    calls: dict[str, int] = {}
    fail_u2_permanently = True

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        calls[url] = calls.get(url, 0) + 1
        if url == "https://docs.example.test/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /support/tickets/\n")
        if url == u1:
            return httpx.Response(200, text="<html><body><article><h1>One</h1><p>Body one</p></article></body></html>")
        if url == u2:
            if fail_u2_permanently:
                return httpx.Response(503, text="Upstream outage")
            return httpx.Response(200, text="<html><body><article><h1>Two</h1><p>Body two</p></article></body></html>")
        if url == u3:
            return httpx.Response(200, text="<html><body><nav>Only Nav</nav></body></html>")
        return httpx.Response(404)

    config = ArticleScrapeConfig(
        discovered_urls_path=discovered_path,
        max_articles=10,
        batch_size=2,
        max_concurrency=2,
        url_filter=None,
        request_delay_seconds=0.0,
        retry_base_delay_seconds=0.0,
        max_retries=2,
    )
    pipeline = ArticleScrapingPipeline(
        test_settings,
        config=config,
        transport=httpx.MockTransport(handler),
    )

    first_run = asyncio.run(pipeline.run())
    assert first_run.status == "partial"
    assert first_run.succeeded_count == 1
    assert first_run.skipped_count == 1
    assert first_run.failed_count == 2
    assert u2 in first_run.failed_urls
    assert u3 in first_run.failed_urls
    assert u4 in first_run.skipped_urls
    assert calls[u1] == 1
    assert calls[u2] == 2  # retried once before failing
    assert u4 not in calls  # never fetched because blocked by robots.txt

    # Resume after u2 recovers; u1 and u4 must NOT be repeated
    fail_u2_permanently = False
    resumed_run = asyncio.run(pipeline.run(resume_run_id=first_run.run_id))
    assert calls[u1] == 1  # not re-fetched
    assert u4 not in calls  # not re-evaluated via HTTP
    assert calls[u2] == 3  # retried once on resume and succeeded
    assert resumed_run.succeeded_count == 1
    assert resumed_run.failed_count == 1  # u3 still has missing content
    assert u3 in resumed_run.failed_urls
    assert "Scrape run" in caplog.text


def test_vision_processor_reports_ocr_capability_honestly_without_not_implemented() -> None:
    from app.processing.vision_processor import VisionProcessor

    processor = VisionProcessor()
    result = asyncio.run(
        processor.interpret(
            image_id="img-1",
            article_id="art-1",
            source_url="https://docs.example.test/a1",
            image_url="https://docs.example.test/shot.png",
            alt_text="Admin DNS settings screenshot",
            caption="Domain Manager tab",
        )
    )
    assert result.image_id == "img-1"
    assert result.article_id == "art-1"
    assert "Admin DNS settings screenshot" in result.summary
    assert result.ocr_status in {"metadata_only", "unavailable"}
    assert result.extracted_text is None
