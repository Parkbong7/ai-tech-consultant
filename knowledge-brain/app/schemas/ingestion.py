from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


class SitemapEntry(BaseModel):
    url: str
    lastmod: datetime | None = None
    changefreq: str | None = None
    priority: float | None = None
    source_sitemap: str | None = None


class DiscoveredUrlsDocument(BaseModel):
    root_sitemap_url: str
    discovered_at: datetime
    user_agent: str
    total_urls: int
    disallowed_count: int = 0
    child_sitemaps: list[str] = Field(default_factory=list)
    disallowed_urls: list[str] = Field(default_factory=list)
    urls: list[SitemapEntry] = Field(default_factory=list)


class SitemapVersionSnapshot(BaseModel):
    version: int
    sitemap_source: str
    sitemap_hash: str
    discovered_at: datetime
    url_count: int
    entries: list[SitemapEntry] = Field(default_factory=list)


class SitemapDiscoveryResult(BaseModel):
    snapshot: SitemapVersionSnapshot
    changed: bool
    entries: list[SitemapEntry]


class BatchCheckpoint(BaseModel):
    run_id: str
    sitemap_source: str
    sitemap_version: int
    batch_size: int
    total_urls: int
    next_index: int = 0
    discovered_urls: list[str] = Field(default_factory=list)
    processed_urls: list[str] = Field(default_factory=list)
    failed_urls: dict[str, str] = Field(default_factory=dict)
    status: Literal["running", "completed", "partial"] = "running"
    created_at: datetime
    updated_at: datetime


class SyncRequest(BaseModel):
    sitemap_source: str | None = None
    max_articles: int | None = Field(default=None, ge=1)
    batch_size: int | None = Field(default=None, ge=1)
    resume_run_id: str | None = None


class IngestionRunResult(BaseModel):
    run_id: str
    sitemap_source: str
    sitemap_version: int
    sitemap_changed: bool
    status: Literal["running", "completed", "partial"]
    total_discovered: int
    processed_in_run: int
    new_articles: list[str] = Field(default_factory=list)
    updated_articles: list[str] = Field(default_factory=list)
    unchanged_articles: list[str] = Field(default_factory=list)
    restored_articles: list[str] = Field(default_factory=list)
    deleted_articles: list[str] = Field(default_factory=list)
    failed_urls: dict[str, str] = Field(default_factory=dict)
