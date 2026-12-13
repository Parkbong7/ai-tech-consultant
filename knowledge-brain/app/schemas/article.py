from datetime import datetime
from pydantic import BaseModel, Field


class ArticleVersionMetadata(BaseModel):
    """Tracks article identity, content hash, versioning, and deletion status."""

    article_id: str
    source_url: str
    content_hash: str
    version: int = 1
    last_modified: datetime
    is_deleted: bool = False
    deleted_at: datetime | None = None
    raw_path: str | None = None


class ArticleHeading(BaseModel):
    level: int
    text: str


class ArticleListBlock(BaseModel):
    ordered: bool = False
    items: list[str] = Field(default_factory=list)


class ArticleImageReference(BaseModel):
    """Links an extracted/downloaded image back to its parent article."""

    image_id: str
    article_id: str
    source_url: str
    image_url: str
    alt_text: str = ""
    caption: str | None = None
    local_path: str | None = None
    downloaded: bool = False
    content_type: str | None = None
    byte_size: int | None = None
    skipped_reason: str | None = None
    ocr_status: str | None = None
    ocr_text: str | None = None


class ProcessedArticle(BaseModel):
    """Structured article record persisted under data/processed/."""

    article_id: str
    source_url: str
    title: str
    main_text: str
    headings: list[ArticleHeading] = Field(default_factory=list)
    paragraphs: list[str] = Field(default_factory=list)
    lists: list[ArticleListBlock] = Field(default_factory=list)
    code_blocks: list[str] = Field(default_factory=list)
    images: list[ArticleImageReference] = Field(default_factory=list)
    last_modified: datetime | None = None
    content_hash: str
    version: int = 1
    raw_path: str | None = None
    processed_path: str | None = None
    extracted_at: datetime
