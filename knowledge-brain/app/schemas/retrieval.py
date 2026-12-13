from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field


class ChunkImageMetadata(BaseModel):
    image_id: str
    image_url: str
    alt_text: str = ""
    local_path: str | None = None
    ocr_status: str | None = None
    ocr_text: str | None = None


class ArticleChunk(BaseModel):
    """Sentence-aware overlapping chunk persisted under data/processed/chunks/."""

    chunk_id: str
    article_id: str
    title: str
    source_url: str
    headings: list[str] = Field(default_factory=list)
    chunk_index: int
    text: str
    char_count: int
    chunk_hash: str
    content_hash: str
    version: int = 1
    images: list[ChunkImageMetadata] = Field(default_factory=list)


class ArticleChunksDocument(BaseModel):
    article_id: str
    title: str
    source_url: str
    chunk_size: int
    chunk_overlap: int
    chunk_count: int
    generated_at: datetime
    chunks: list[ArticleChunk] = Field(default_factory=list)


class ChunkingSummary(BaseModel):
    articles_processed: int
    total_chunks: int
    output_dir: str
    chunk_files: list[str] = Field(default_factory=list)


class IndexingResult(BaseModel):
    total_chunks: int
    indexed_in_run: int
    skipped_unchanged: int
    failed_count: int
    failed_chunks: dict[str, str] = Field(default_factory=dict)
    collection_count: int


class RetrievedChunk(BaseModel):
    chunk_id: str
    article_id: str
    title: str
    source_url: str
    chunk_index: int
    text: str
    score: float
    headings: list[str] = Field(default_factory=list)
    images: list[ChunkImageMetadata] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class SearchRequest(BaseModel):
    query: str = Field(min_length=1)
    top_k: int = Field(default=5, ge=1, le=50)


class SearchResponse(BaseModel):
    query: str
    top_k: int
    total_results: int
    results: list[RetrievedChunk] = Field(default_factory=list)
