import asyncio
from dataclasses import dataclass
from pathlib import Path
import time
from urllib.parse import unquote, urlparse

import httpx

from app.ingestion.retry import RetryConfig, retry_async
from app.ingestion.robots import RobotsChecker


class RobotsBlockedError(RuntimeError):
    """Raised when robots.txt disallows fetching a target URL."""


class ImageFetchSkipped(RuntimeError):
    """Raised when an image response is non-image or exceeds size limits."""


@dataclass(frozen=True)
class FetchedResource:
    content: bytes
    content_type: str | None = None
    last_modified: str | None = None


def _is_http_url(source: str) -> bool:
    return source.startswith("http://") or source.startswith("https://")


def _file_uri_to_path(uri: str) -> Path:
    parsed = urlparse(uri)
    raw_path = unquote(parsed.path)
    if len(raw_path) >= 3 and raw_path[0] == "/" and raw_path[2] == ":":
        raw_path = raw_path[1:]
    return Path(raw_path)


class ArticleScraper:
    """Fetches article pages and selective images asynchronously with robots.txt, delays, timeouts, and retries."""

    def __init__(
        self,
        raw_dir: Path,
        *,
        retry_config: RetryConfig | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        user_agent: str = "AITechConsultantBot/0.1 (+https://example.local/bot)",
        timeout_seconds: float = 15.0,
        request_delay_seconds: float = 0.0,
        respect_robots_txt: bool = False,
        robots_checker: RobotsChecker | None = None,
    ) -> None:
        self.raw_dir = raw_dir
        self.retry_config = retry_config or RetryConfig()
        self.transport = transport
        self.user_agent = user_agent
        self.timeout_seconds = timeout_seconds
        self.request_delay_seconds = request_delay_seconds
        self.respect_robots_txt = respect_robots_txt
        self.robots = robots_checker or RobotsChecker(
            user_agent=user_agent,
            timeout_seconds=timeout_seconds,
            retry_config=self.retry_config,
            transport=transport,
        )
        self._host_locks: dict[str, asyncio.Lock] = {}
        self._last_request_at: dict[str, float] = {}

    async def _enforce_delay(self, url: str) -> None:
        parsed = urlparse(url)
        host = parsed.netloc
        lock = self._host_locks.setdefault(host, asyncio.Lock())
        async with lock:
            delay = self.request_delay_seconds
            if self.respect_robots_txt and parsed.scheme in ("http", "https"):
                crawl_delay = await self.robots.get_crawl_delay(url)
                if crawl_delay is not None:
                    delay = max(delay, crawl_delay)
            last_at = self._last_request_at.get(host)
            if last_at is not None and delay > 0:
                remaining = delay - (time.monotonic() - last_at)
                if remaining > 0:
                    await asyncio.sleep(remaining)
            self._last_request_at[host] = time.monotonic()

    async def can_fetch(self, url: str) -> bool:
        if not self.respect_robots_txt or not _is_http_url(url):
            return True
        return await self.robots.can_fetch(url)

    async def fetch_resource(self, source_url: str) -> FetchedResource:
        if _is_http_url(source_url):
            if not await self.can_fetch(source_url):
                raise RobotsBlockedError(f"Disallowed by robots.txt: {source_url}")

            await self._enforce_delay(source_url)

            async def _get() -> FetchedResource:
                async with httpx.AsyncClient(
                    transport=self.transport,
                    timeout=httpx.Timeout(self.timeout_seconds),
                    follow_redirects=True,
                    headers={"User-Agent": self.user_agent},
                ) as client:
                    response = await client.get(source_url)
                    response.raise_for_status()
                    return FetchedResource(
                        content=response.content,
                        content_type=response.headers.get("Content-Type"),
                        last_modified=response.headers.get("Last-Modified"),
                    )

            return await retry_async(_get, config=self.retry_config)

        path = _file_uri_to_path(source_url) if source_url.startswith("file://") else Path(source_url)
        return FetchedResource(content=path.read_bytes())

    async def fetch_bytes(self, source_url: str) -> bytes:
        resource = await self.fetch_resource(source_url)
        return resource.content

    async def fetch_image(self, image_url: str, *, max_bytes: int) -> tuple[bytes, str | None]:
        if not await self.can_fetch(image_url):
            raise RobotsBlockedError(f"Image disallowed by robots.txt: {image_url}")

        await self._enforce_delay(image_url)

        async def _get_image() -> tuple[bytes, str | None]:
            async with httpx.AsyncClient(
                transport=self.transport,
                timeout=httpx.Timeout(self.timeout_seconds),
                follow_redirects=True,
                headers={"User-Agent": self.user_agent},
            ) as client:
                response = await client.get(image_url)
                response.raise_for_status()
                content_type = response.headers.get("Content-Type")
                if content_type and not content_type.lower().startswith("image/"):
                    raise ImageFetchSkipped(f"non_image_content_type:{content_type}")
                if "svg" in (content_type or "").lower():
                    raise ImageFetchSkipped("svg_image")
                if len(response.content) > max_bytes:
                    raise ImageFetchSkipped("exceeds_max_image_bytes")
                return response.content, content_type

        return await retry_async(_get_image, config=self.retry_config)

    def build_raw_path(self, article_id: str, version: int) -> Path:
        return self.raw_dir / article_id / f"v{version}.html"

    def save_raw(self, article_id: str, version: int, content: bytes) -> Path:
        target = self.build_raw_path(article_id, version)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return target
