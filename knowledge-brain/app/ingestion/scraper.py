from pathlib import Path
from urllib.parse import unquote, urlparse

import httpx

from app.ingestion.retry import RetryConfig, retry_async


def _is_http_url(source: str) -> bool:
    return source.startswith("http://") or source.startswith("https://")


def _file_uri_to_path(uri: str) -> Path:
    parsed = urlparse(uri)
    raw_path = unquote(parsed.path)
    if len(raw_path) >= 3 and raw_path[0] == "/" and raw_path[2] == ":":
        raw_path = raw_path[1:]
    return Path(raw_path)


class ArticleScraper:
    """Fetches raw article content with retry handling and persists raw payloads to data/raw/."""

    def __init__(
        self,
        raw_dir: Path,
        *,
        retry_config: RetryConfig | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.raw_dir = raw_dir
        self.retry_config = retry_config or RetryConfig()
        self.transport = transport

    async def fetch_bytes(self, source_url: str) -> bytes:
        if _is_http_url(source_url):
            async def _get() -> bytes:
                async with httpx.AsyncClient(transport=self.transport, timeout=15.0) as client:
                    response = await client.get(source_url)
                    response.raise_for_status()
                    return response.content

            return await retry_async(_get, config=self.retry_config)

        path = _file_uri_to_path(source_url) if source_url.startswith("file://") else Path(source_url)
        return path.read_bytes()

    def build_raw_path(self, article_id: str, version: int) -> Path:
        return self.raw_dir / article_id / f"v{version}.html"

    def save_raw(self, article_id: str, version: int, content: bytes) -> Path:
        target = self.build_raw_path(article_id, version)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return target
