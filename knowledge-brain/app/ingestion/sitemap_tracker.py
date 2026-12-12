import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse
import xml.etree.ElementTree as ET

import httpx

from app.ingestion.retry import RetryConfig, retry_async
from app.schemas.ingestion import (
    SitemapDiscoveryResult,
    SitemapEntry,
    SitemapVersionSnapshot,
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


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


def _is_http_url(source: str) -> bool:
    return source.startswith("http://") or source.startswith("https://")


def _file_uri_to_path(uri: str) -> Path:
    parsed = urlparse(uri)
    raw_path = unquote(parsed.path)
    if len(raw_path) >= 3 and raw_path[0] == "/" and raw_path[2] == ":":
        raw_path = raw_path[1:]
    return Path(raw_path)


def _resolve_loc(loc: str, parent_source: str) -> str:
    if _is_http_url(loc) or loc.startswith("file://"):
        return loc
    if _is_http_url(parent_source):
        return urljoin(parent_source, loc)
    parent_path = _file_uri_to_path(parent_source) if parent_source.startswith("file://") else Path(parent_source)
    return str((parent_path.parent / loc).resolve())


class SitemapTracker:
    """Discovers XML sitemaps (urlset & sitemapindex) and versions snapshots on disk."""

    def __init__(
        self,
        sync_dir: Path,
        *,
        retry_config: RetryConfig | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.sitemaps_dir = sync_dir / "sitemaps"
        self.history_file = self.sitemaps_dir / "history.json"
        self.retry_config = retry_config or RetryConfig()
        self.transport = transport

    async def _fetch_xml(self, source: str) -> str:
        if _is_http_url(source):
            async def _get() -> str:
                async with httpx.AsyncClient(transport=self.transport, timeout=15.0) as client:
                    response = await client.get(source)
                    response.raise_for_status()
                    return response.text

            return await retry_async(_get, config=self.retry_config)

        path = _file_uri_to_path(source) if source.startswith("file://") else Path(source)
        return path.read_text(encoding="utf-8")

    async def _collect_entries(
        self,
        source: str,
        visited: set[str],
    ) -> list[SitemapEntry]:
        canonical = str(Path(source).resolve()) if not _is_http_url(source) and not source.startswith("file://") else source
        if canonical in visited:
            return []
        visited.add(canonical)

        xml_text = await self._fetch_xml(canonical)
        root = ET.fromstring(xml_text)
        root_name = _strip_ns(root.tag)

        entries: list[SitemapEntry] = []
        if root_name == "sitemapindex":
            for child in root:
                if _strip_ns(child.tag) != "sitemap":
                    continue
                loc_el = next((c for c in child if _strip_ns(c.tag) == "loc"), None)
                if loc_el is not None and loc_el.text:
                    child_source = _resolve_loc(loc_el.text.strip(), canonical)
                    entries.extend(await self._collect_entries(child_source, visited))
        elif root_name == "urlset":
            for child in root:
                if _strip_ns(child.tag) != "url":
                    continue
                loc_el = next((c for c in child if _strip_ns(c.tag) == "loc"), None)
                if loc_el is None or not loc_el.text:
                    continue
                lastmod_el = next((c for c in child if _strip_ns(c.tag) == "lastmod"), None)
                resolved_url = _resolve_loc(loc_el.text.strip(), canonical)
                entries.append(
                    SitemapEntry(
                        url=resolved_url,
                        lastmod=_parse_datetime(lastmod_el.text if lastmod_el is not None else None),
                    )
                )
        else:
            raise ValueError(f"Unsupported sitemap root element: {root_name}")

        return entries

    @staticmethod
    def _compute_sitemap_hash(entries: list[SitemapEntry]) -> str:
        payload = json.dumps(
            [
                {
                    "url": e.url,
                    "lastmod": e.lastmod.isoformat() if e.lastmod else None,
                }
                for e in sorted(entries, key=lambda item: item.url)
            ],
            sort_keys=True,
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def load_history(self) -> list[SitemapVersionSnapshot]:
        if not self.history_file.exists():
            return []
        raw = json.loads(self.history_file.read_text(encoding="utf-8"))
        return [SitemapVersionSnapshot.model_validate(item) for item in raw]

    def _save_snapshot(self, history: list[SitemapVersionSnapshot], snapshot: SitemapVersionSnapshot) -> None:
        self.sitemaps_dir.mkdir(parents=True, exist_ok=True)
        snapshot_path = self.sitemaps_dir / f"v{snapshot.version}.json"
        snapshot_path.write_text(snapshot.model_dump_json(indent=2), encoding="utf-8")
        self.history_file.write_text(
            json.dumps([item.model_dump(mode="json") for item in history], indent=2),
            encoding="utf-8",
        )

    async def discover_and_track(self, sitemap_source: str) -> SitemapDiscoveryResult:
        """Discover URLs from a sitemap and record a new version snapshot if changed."""
        entries = await self._collect_entries(sitemap_source, visited=set())
        deduped: dict[str, SitemapEntry] = {}
        for entry in entries:
            deduped[entry.url] = entry
        ordered_entries = list(deduped.values())

        sitemap_hash = self._compute_sitemap_hash(ordered_entries)
        history = self.load_history()
        latest = history[-1] if history else None

        if latest is not None and latest.sitemap_hash == sitemap_hash:
            return SitemapDiscoveryResult(snapshot=latest, changed=False, entries=ordered_entries)

        next_version = (latest.version + 1) if latest is not None else 1
        snapshot = SitemapVersionSnapshot(
            version=next_version,
            sitemap_source=sitemap_source,
            sitemap_hash=sitemap_hash,
            discovered_at=_utc_now(),
            url_count=len(ordered_entries),
            entries=ordered_entries,
        )
        history.append(snapshot)
        self._save_snapshot(history, snapshot)
        return SitemapDiscoveryResult(snapshot=snapshot, changed=True, entries=ordered_entries)
