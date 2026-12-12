from datetime import datetime
from pydantic import BaseModel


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
