import asyncio
import json
from pathlib import Path
import time

import httpx
import pytest

from app.ingestion.sitemap_discovery import (
    RobotsDisallowedError,
    SitemapDiscoveryConfig,
    SitemapDiscoveryError,
    SitemapDiscoveryService,
    SitemapParseError,
)


def test_discover_urlset_metadata_and_save_json(tmp_path: Path) -> None:
    output_file = tmp_path / "sync" / "discovered_urls.json"

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://support.brilliantdirectories.com/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        if str(request.url) == "https://support.brilliantdirectories.com/support/sitemap.xml":
            xml = """<?xml version="1.0" encoding="UTF-8"?>
            <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
              <url>
                <loc>https://support.brilliantdirectories.com/support/solutions/articles/1001</loc>
                <lastmod>2026-11-01T10:00:00Z</lastmod>
                <changefreq>weekly</changefreq>
                <priority>0.8</priority>
              </url>
              <url>
                <loc>https://support.brilliantdirectories.com/support/solutions/articles/1002</loc>
                <lastmod>2026-11-02T12:00:00Z</lastmod>
              </url>
            </urlset>"""
            return httpx.Response(200, text=xml)
        return httpx.Response(404)

    service = SitemapDiscoveryService(
        SitemapDiscoveryConfig(
            request_delay_seconds=0.0,
            retry_base_delay_seconds=0.0,
            output_path=output_file,
        ),
        transport=httpx.MockTransport(handler),
    )

    doc = asyncio.run(service.discover("https://support.brilliantdirectories.com/support/sitemap.xml"))
    assert doc.total_urls == 2
    assert doc.disallowed_count == 0
    assert doc.urls[0].changefreq == "weekly"
    assert doc.urls[0].priority == 0.8
    assert doc.urls[0].lastmod is not None
    assert output_file.exists()

    persisted = json.loads(output_file.read_text(encoding="utf-8"))
    assert persisted["total_urls"] == 2
    assert len(persisted["urls"]) == 2


def test_discover_sitemapindex_and_deduplicate_urls(tmp_path: Path) -> None:
    output_file = tmp_path / "discovered_urls.json"

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://docs.example.test/robots.txt":
            return httpx.Response(404)
        if url == "https://docs.example.test/sitemap.xml":
            xml = """<?xml version="1.0" encoding="UTF-8"?>
            <sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
              <sitemap><loc>https://docs.example.test/sitemap-1.xml</loc></sitemap>
              <sitemap><loc>https://docs.example.test/sitemap-2.xml</loc></sitemap>
            </sitemapindex>"""
            return httpx.Response(200, text=xml)
        if url == "https://docs.example.test/sitemap-1.xml":
            xml = """<?xml version="1.0" encoding="UTF-8"?>
            <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
              <url><loc>https://docs.example.test/a1</loc></url>
              <url><loc>https://docs.example.test/a2</loc></url>
            </urlset>"""
            return httpx.Response(200, text=xml)
        if url == "https://docs.example.test/sitemap-2.xml":
            xml = """<?xml version="1.0" encoding="UTF-8"?>
            <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
              <url>
                <loc>https://docs.example.test/a2</loc>
                <lastmod>2026-12-01T00:00:00Z</lastmod>
              </url>
              <url><loc>https://docs.example.test/a3</loc></url>
            </urlset>"""
            return httpx.Response(200, text=xml)
        return httpx.Response(404)

    service = SitemapDiscoveryService(
        SitemapDiscoveryConfig(
            request_delay_seconds=0.0,
            retry_base_delay_seconds=0.0,
            output_path=output_file,
        ),
        transport=httpx.MockTransport(handler),
    )

    doc = asyncio.run(service.discover("https://docs.example.test/sitemap.xml"))
    assert len(doc.child_sitemaps) == 2
    assert doc.total_urls == 3
    urls = [item.url for item in doc.urls]
    assert urls == [
        "https://docs.example.test/a1",
        "https://docs.example.test/a2",
        "https://docs.example.test/a3",
    ]
    # Duplicate URL merged missing lastmod from child sitemap-2
    assert doc.urls[1].lastmod is not None


def test_respects_robots_txt_disallow_and_root_block(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://docs.example.test/robots.txt":
            return httpx.Response(
                200,
                text=(
                    "User-agent: *\n"
                    "Disallow: /private/\n"
                    "Allow: /private/public-faq\n"
                ),
            )
        if url == "https://docs.example.test/sitemap.xml":
            xml = """<?xml version="1.0" encoding="UTF-8"?>
            <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
              <url><loc>https://docs.example.test/public/article-1</loc></url>
              <url><loc>https://docs.example.test/private/secret</loc></url>
              <url><loc>https://docs.example.test/private/public-faq</loc></url>
            </urlset>"""
            return httpx.Response(200, text=xml)
        if url == "https://blocked.example.test/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /\n")
        return httpx.Response(404)

    service = SitemapDiscoveryService(
        SitemapDiscoveryConfig(
            request_delay_seconds=0.0,
            retry_base_delay_seconds=0.0,
            output_path=tmp_path / "out.json",
        ),
        transport=httpx.MockTransport(handler),
    )

    doc = asyncio.run(service.discover("https://docs.example.test/sitemap.xml"))
    assert [u.url for u in doc.urls] == [
        "https://docs.example.test/public/article-1",
        "https://docs.example.test/private/public-faq",
    ]
    assert doc.disallowed_count == 1
    assert doc.disallowed_urls == ["https://docs.example.test/private/secret"]

    with pytest.raises(RobotsDisallowedError):
        asyncio.run(service.discover("https://blocked.example.test/sitemap.xml"))


def test_rejects_unsafe_xml_and_handles_malformed_xml(tmp_path: Path) -> None:
    def unsafe_handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).endswith("/robots.txt"):
            return httpx.Response(404)
        return httpx.Response(
            200,
            text='<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><urlset/>',
        )

    unsafe_service = SitemapDiscoveryService(
        SitemapDiscoveryConfig(request_delay_seconds=0.0, output_path=tmp_path / "u.json"),
        transport=httpx.MockTransport(unsafe_handler),
    )
    with pytest.raises(SitemapParseError, match="DOCTYPE|ENTITY"):
        asyncio.run(unsafe_service.discover("https://unsafe.example.test/sitemap.xml"))

    def malformed_handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).endswith("/robots.txt"):
            return httpx.Response(404)
        return httpx.Response(200, text="<urlset><url><loc>unclosed")

    malformed_service = SitemapDiscoveryService(
        SitemapDiscoveryConfig(request_delay_seconds=0.0, output_path=tmp_path / "m.json"),
        transport=httpx.MockTransport(malformed_handler),
    )
    with pytest.raises(SitemapParseError, match="Malformed"):
        asyncio.run(malformed_service.discover("https://bad.example.test/sitemap.xml"))


def test_retries_transient_timeout_and_enforces_delay(tmp_path: Path) -> None:
    calls: dict[str, int] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        calls[url] = calls.get(url, 0) + 1
        if url == "https://retry.example.test/robots.txt":
            return httpx.Response(200, text="User-agent: *\nCrawl-delay: 0.05\n")
        if url == "https://retry.example.test/sitemap.xml":
            if calls[url] == 1:
                raise httpx.ReadTimeout("simulated timeout")
            if calls[url] == 2:
                return httpx.Response(503, text="busy")
            xml = """<?xml version="1.0" encoding="UTF-8"?>
            <sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
              <sitemap><loc>https://retry.example.test/child.xml</loc></sitemap>
            </sitemapindex>"""
            return httpx.Response(200, text=xml)
        if url == "https://retry.example.test/child.xml":
            return httpx.Response(
                200,
                text='<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://retry.example.test/p1</loc></url></urlset>',
            )
        return httpx.Response(404)

    service = SitemapDiscoveryService(
        SitemapDiscoveryConfig(
            max_retries=3,
            retry_base_delay_seconds=0.0,
            request_delay_seconds=0.02,
            output_path=tmp_path / "retry.json",
        ),
        transport=httpx.MockTransport(handler),
    )

    started = time.monotonic()
    doc = asyncio.run(service.discover("https://retry.example.test/sitemap.xml"))
    elapsed = time.monotonic() - started

    assert calls["https://retry.example.test/sitemap.xml"] == 3
    assert doc.total_urls == 1
    assert elapsed >= 0.03  # Crawl-delay (0.05s) applied between root and child sitemap

    def permanent_fail(request: httpx.Request) -> httpx.Response:
        if str(request.url).endswith("/robots.txt"):
            return httpx.Response(404)
        return httpx.Response(500, text="down")

    failing_service = SitemapDiscoveryService(
        SitemapDiscoveryConfig(
            max_retries=2,
            retry_base_delay_seconds=0.0,
            request_delay_seconds=0.0,
            output_path=tmp_path / "fail.json",
        ),
        transport=httpx.MockTransport(permanent_fail),
    )
    with pytest.raises(SitemapDiscoveryError):
        asyncio.run(failing_service.discover("https://fail.example.test/sitemap.xml"))
