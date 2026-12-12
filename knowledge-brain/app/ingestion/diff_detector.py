import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from app.schemas.article import ArticleVersionMetadata


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def compute_article_id(source_url: str) -> str:
    """Generate a stable deterministic article ID from its canonical source URL."""
    return hashlib.sha256(source_url.strip().encode("utf-8")).hexdigest()[:16]


def compute_content_hash(raw_bytes: bytes) -> str:
    """Compute SHA-256 hash of raw fetched content."""
    return hashlib.sha256(raw_bytes).hexdigest()


ChangeStatus = Literal["new", "updated", "unchanged", "restored"]


class ArticleRegistry:
    """Persists article version metadata, content hashes, and deletion tombstones."""

    def __init__(self, sync_dir: Path) -> None:
        self.sync_dir = sync_dir
        self.index_file = sync_dir / "articles_index.json"
        self._records: dict[str, ArticleVersionMetadata] = self._load()

    def _load(self) -> dict[str, ArticleVersionMetadata]:
        if not self.index_file.exists():
            return {}
        raw = json.loads(self.index_file.read_text(encoding="utf-8"))
        return {
            article_id: ArticleVersionMetadata.model_validate(payload)
            for article_id, payload in raw.items()
        }

    def save(self) -> None:
        self.sync_dir.mkdir(parents=True, exist_ok=True)
        serialized = {
            article_id: record.model_dump(mode="json")
            for article_id, record in sorted(self._records.items())
        }
        self.index_file.write_text(json.dumps(serialized, indent=2), encoding="utf-8")

    def get_by_url(self, source_url: str) -> ArticleVersionMetadata | None:
        return self._records.get(compute_article_id(source_url))

    def list_articles(self, *, include_deleted: bool = True) -> list[ArticleVersionMetadata]:
        records = list(self._records.values())
        if not include_deleted:
            records = [r for r in records if not r.is_deleted]
        return sorted(records, key=lambda r: r.source_url)

    def upsert_fetched_article(
        self,
        *,
        source_url: str,
        content_hash: str,
        last_modified: datetime | None,
        raw_path_resolver: callable,
    ) -> tuple[ChangeStatus, ArticleVersionMetadata]:
        """Classify a fetched article against tracked metadata and return its updated record."""
        article_id = compute_article_id(source_url)
        existing = self._records.get(article_id)
        effective_modified = last_modified or _utc_now()

        if existing is None:
            record = ArticleVersionMetadata(
                article_id=article_id,
                source_url=source_url,
                content_hash=content_hash,
                version=1,
                last_modified=effective_modified,
                is_deleted=False,
                deleted_at=None,
                raw_path=raw_path_resolver(article_id, 1),
            )
            self._records[article_id] = record
            return "new", record

        if existing.is_deleted:
            next_version = existing.version + 1
            record = ArticleVersionMetadata(
                article_id=article_id,
                source_url=source_url,
                content_hash=content_hash,
                version=next_version,
                last_modified=effective_modified,
                is_deleted=False,
                deleted_at=None,
                raw_path=raw_path_resolver(article_id, next_version),
            )
            self._records[article_id] = record
            return "restored", record

        if existing.content_hash != content_hash:
            next_version = existing.version + 1
            record = ArticleVersionMetadata(
                article_id=article_id,
                source_url=source_url,
                content_hash=content_hash,
                version=next_version,
                last_modified=effective_modified,
                is_deleted=False,
                deleted_at=None,
                raw_path=raw_path_resolver(article_id, next_version),
            )
            self._records[article_id] = record
            return "updated", record

        return "unchanged", existing

    def mark_deleted_missing(self, active_urls: set[str]) -> list[ArticleVersionMetadata]:
        """Mark previously active articles absent from the latest full sitemap as deleted."""
        deleted_now: list[ArticleVersionMetadata] = []
        now = _utc_now()
        for article_id, record in list(self._records.items()):
            if not record.is_deleted and record.source_url not in active_urls:
                updated = ArticleVersionMetadata(
                    article_id=record.article_id,
                    source_url=record.source_url,
                    content_hash=record.content_hash,
                    version=record.version + 1,
                    last_modified=now,
                    is_deleted=True,
                    deleted_at=now,
                    raw_path=record.raw_path,
                )
                self._records[article_id] = updated
                deleted_now.append(updated)
        return deleted_now
