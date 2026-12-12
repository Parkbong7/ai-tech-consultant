import argparse
import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import time
from urllib.parse import urljoin, urlparse
import xml.etree.ElementTree as ET

import httpx

from app.core.config import settings
from app.ingestion.retry import RetryConfig, retry_async
from app.ingestion.robots import RobotsChecker
from app.schemas.ingestion import DiscoveredUrlsDocument, SitemapEntry

try:
    from lxml import etree as lxml_etree
except ImportError:  # pragma: no cover - fallback when lxml is absent
    lxml_etree = None

_UNSAFE_XML_PATTERN = re.compile(r"<!\s*(DOCTYPE|ENTITY)\b", re.IGNORECASE)


class SitemapDiscoveryError(RuntimeError):
    """Base error for sitemap discovery failures."""


class SitemapParseError(SitemapDiscoveryError):
    """Raised when sitemap XML is unsafe or malformed."""


class RobotsDisallowedError(SitemapDiscoveryError):
    """Raised when robots.txt prohibits fetching the root sitemap."""


@dataclass(frozen=True)
class SitemapDiscoveryConfig:
    user_agent: str = settings.crawler_user_agent
    timeout_seconds: float = settings.ingestion_timeout_seconds
    request_delay_seconds: float = settings.ingestion_request_delay_seconds
    respect_robots_txt: bool = settings.respect_robots_txt
    max_retries: int = settings.ingestion_max_retries
    retry_base_delay_seconds: float = settings.ingestion_retry_base_delay_seconds
    output_path: Path = settings.sync_dir / "discovered_urls.json"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _strip_ns(tag: object) -> str:
    tag_str = str(tag)
    return tag_str.split("}", 1)[-1] if "}" in tag_str else tag_str


def _parse_datetime(raw: str | None) -> datetime | None:
    if not raw:
        return None
    normalized = raw.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(normalized)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _parse_priority(raw: str | None) -> float | None:
    if not raw:
        return None
    try:
        return float(raw.strip())
    except ValueError:
        return None


def safe_parse_xml(xml_bytes: bytes | str) -> ET.Element | object:
    """Parse XML safely while blocking DTD/XXE and entity expansion payloads."""
    raw_text = xml_bytes.decode("utf-8", errors="replace") if isinstance(xml_bytes, bytes) else xml_bytes
    if _UNSAFE_XML_PATTERN.search(raw_text):
        raise SitemapParseError("Rejected unsafe XML containing DOCTYPE or ENTITY declarations.")

    raw_bytes = raw_text.encode("utf-8")
    try:
        if lxml_etree is not None:
            parser = lxml_etree.XMLParser(
                resolve_entities=False,
                no_network=True,
                dtd_validation=False,
                load_dtd=False,
                huge_tree=False,
            )
            return lxml_etree.fromstring(raw_bytes, parser=parser)
        return ET.fromstring(raw_text)
    except Exception as exc:
        raise SitemapParseError(f"Malformed sitemap XML: {exc}") from exc


def _extract_child_text(parent: object, child_name: str) -> str | None:
    for child in parent:  # type: ignore[attr-defined]
        tag = getattr(child, "tag", None)
        if isinstance(tag, str) and _strip_ns(tag) == child_name:
            text = getattr(child, "text", None)
            return text.strip() if text else None
    return None


class SitemapDiscoveryService:
    """Async httpx sitemap discovery service with robots.txt, retries, delays, and JSON export."""

    def __init__(
        self,
        config: SitemapDiscoveryConfig | None = None,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.config = config or SitemapDiscoveryConfig()
        self.transport = transport
        self.retry_config = RetryConfig(
            max_attempts=self.config.max_retries,
            base_delay_seconds=self.config.retry_base_delay_seconds,
        )
        self.robots = RobotsChecker(
            user_agent=self.config.user_agent,
            timeout_seconds=self.config.timeout_seconds,
            retry_config=self.retry_config,
            transport=self.transport,
        )
        self._last_request_at: dict[str, float] = {}

    async def _enforce_delay(self, url: str) -> None:
        parsed = urlparse(url)
        host = parsed.netloc
        delay = self.config.request_delay_seconds
        if self.config.respect_robots_txt and parsed.scheme in ("http", "https"):
            crawl_delay = await self.robots.get_crawl_delay(url)
            if crawl_delay is not None:
                delay = max(delay, crawl_delay)

        last_at = self._last_request_at.get(host)
        if last_at is not None and delay > 0:
            elapsed = time.monotonic() - last_at
            remaining = delay - elapsed
            if remaining > 0:
                await asyncio.sleep(remaining)
        self._last_request_at[host] = time.monotonic()

    async def _fetch_sitemap_xml(self, url: str) -> bytes:
        if self.config.respect_robots_txt:
            allowed = await self.robots.can_fetch(url)
            if not allowed:
                raise RobotsDisallowedError(f"Blocked by robots.txt for {url}")

        await self._enforce_delay(url)

        async def _get() -> bytes:
            async with httpx.AsyncClient(
                transport=self.transport,
                timeout=httpx.Timeout(self.config.timeout_seconds),
                follow_redirects=True,
                headers={"User-Agent": self.config.user_agent},
            ) as client:
                response = await client.get(url)
                response.raise_for_status()
                return response.content

        try:
            return await retry_async(_get, config=self.retry_config)
        except SitemapDiscoveryError:
            raise
        except Exception as exc:
            raise SitemapDiscoveryError(f"Failed to fetch sitemap {url}: {exc}") from exc

    async def _collect_recursive(
        self,
        sitemap_url: str,
        *,
        visited_sitemaps: set[str],
        child_sitemaps: list[str],
        seen_entries: dict[str, SitemapEntry],
        disallowed_urls: list[str],
        seen_disallowed: set[str],
    ) -> None:
        normalized_sitemap = sitemap_url.strip()
        if normalized_sitemap in visited_sitemaps:
            return
        visited_sitemaps.add(normalized_sitemap)

        xml_bytes = await self._fetch_sitemap_xml(normalized_sitemap)
        root = safe_parse_xml(xml_bytes)
        root_name = _strip_ns(getattr(root, "tag", ""))

        if root_name == "sitemapindex":
            for child in root:  # type: ignore[attr-defined]
                tag = getattr(child, "tag", None)
                if not isinstance(tag, str) or _strip_ns(tag) != "sitemap":
                    continue
                loc = _extract_child_text(child, "loc")
                if not loc:
                    continue
                child_url = urljoin(normalized_sitemap, loc)
                if child_url not in child_sitemaps:
                    child_sitemaps.append(child_url)
                if self.config.respect_robots_txt and not await self.robots.can_fetch(child_url):
                    if child_url not in seen_disallowed:
                        seen_disallowed.add(child_url)
                        disallowed_urls.append(child_url)
                    continue
                await self._collect_recursive(
                    child_url,
                    visited_sitemaps=visited_sitemaps,
                    child_sitemaps=child_sitemaps,
                    seen_entries=seen_entries,
                    disallowed_urls=disallowed_urls,
                    seen_disallowed=seen_disallowed,
                )
        elif root_name == "urlset":
            for child in root:  # type: ignore[attr-defined]
                tag = getattr(child, "tag", None)
                if not isinstance(tag, str) or _strip_ns(tag) != "url":
                    continue
                loc = _extract_child_text(child, "loc")
                if not loc:
                    continue
                article_url = urljoin(normalized_sitemap, loc)

                if self.config.respect_robots_txt and not await self.robots.can_fetch(article_url):
                    if article_url not in seen_disallowed:
                        seen_disallowed.add(article_url)
                        disallowed_urls.append(article_url)
                    continue

                entry = SitemapEntry(
                    url=article_url,
                    lastmod=_parse_datetime(_extract_child_text(child, "lastmod")),
                    changefreq=_extract_child_text(child, "changefreq"),
                    priority=_parse_priority(_extract_child_text(child, "priority")),
                    source_sitemap=normalized_sitemap,
                )
                existing = seen_entries.get(article_url)
                if existing is None:
                    seen_entries[article_url] = entry
                else:
                    # Merge missing metadata on duplicate URL without duplicating entry
                    seen_entries[article_url] = existing.model_copy(
                        update={
                            "lastmod": existing.lastmod or entry.lastmod,
                            "changefreq": existing.changefreq or entry.changefreq,
                            "priority": existing.priority if existing.priority is not None else entry.priority,
                        }
                    )
        else:
            raise SitemapParseError(f"Unsupported sitemap root element: {root_name}")

    async def discover(
        self,
        sitemap_url: str | None = None,
        *,
        save_output: bool = True,
    ) -> DiscoveredUrlsDocument:
        """Fetch sitemap(s), filter via robots.txt, deduplicate URLs, and save JSON."""
        target_url = (sitemap_url or settings.default_sitemap_url).strip()
        visited_sitemaps: set[str] = set()
        child_sitemaps: list[str] = []
        seen_entries: dict[str, SitemapEntry] = {}
        disallowed_urls: list[str] = []
        seen_disallowed: set[str] = set()

        await self._collect_recursive(
            target_url,
            visited_sitemaps=visited_sitemaps,
            child_sitemaps=child_sitemaps,
            seen_entries=seen_entries,
            disallowed_urls=disallowed_urls,
            seen_disallowed=seen_disallowed,
        )

        entries = list(seen_entries.values())
        document = DiscoveredUrlsDocument(
            root_sitemap_url=target_url,
            discovered_at=_utc_now(),
            user_agent=self.config.user_agent,
            total_urls=len(entries),
            disallowed_count=len(disallowed_urls),
            child_sitemaps=child_sitemaps,
            disallowed_urls=disallowed_urls,
            urls=entries,
        )

        if save_output:
            self.config.output_path.parent.mkdir(parents=True, exist_ok=True)
            self.config.output_path.write_text(
                document.model_dump_json(indent=2),
                encoding="utf-8",
            )

        return document


async def _run_cli(args: argparse.Namespace) -> None:
    config = SitemapDiscoveryConfig(
        timeout_seconds=args.timeout,
        request_delay_seconds=args.delay,
        respect_robots_txt=not args.ignore_robots,
        output_path=Path(args.output),
    )
    service = SitemapDiscoveryService(config)
    result = await service.discover(args.url, save_output=True)
    print(
        json.dumps(
            {
                "root_sitemap_url": result.root_sitemap_url,
                "total_urls": result.total_urls,
                "child_sitemaps_count": len(result.child_sitemaps),
                "disallowed_count": result.disallowed_count,
                "output_path": str(config.output_path),
            },
            indent=2,
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Discover article URLs from an XML sitemap.")
    parser.add_argument(
        "--url",
        default=settings.default_sitemap_url,
        help="Root sitemap XML URL.",
    )
    parser.add_argument(
        "--output",
        default=str(settings.sync_dir / "discovered_urls.json"),
        help="Path to write discovered URLs JSON.",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=settings.ingestion_request_delay_seconds,
        help="Delay in seconds between HTTP requests.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=settings.ingestion_timeout_seconds,
        help="HTTP request timeout in seconds.",
    )
    parser.add_argument(
        "--ignore-robots",
        action="store_true",
        help="Bypass robots.txt checks (disabled by default).",
    )
    args = parser.parse_args()
    asyncio.run(_run_cli(args))


if __name__ == "__main__":
    main()
