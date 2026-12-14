from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


class SourceCitation(BaseModel):
    """Citation derived strictly from an actual retrieved vector-store record."""

    chunk_id: str
    article_id: str
    title: str
    source_url: str
    supporting_excerpt: str
    relevance_score: float


class AskRequest(BaseModel):
    question: str = Field(min_length=1)
    top_k: int = Field(default=5, ge=1, le=20)


class AskResponse(BaseModel):
    question: str
    answer: str
    grounded: bool
    insufficient_evidence: bool
    provider: str
    model: str
    citations: list[SourceCitation] = Field(default_factory=list)


class VectorStoreStatus(BaseModel):
    status: Literal["ok", "empty", "error"]
    collection: str
    chunk_count: int
    detail: str | None = None


class KnowledgeHealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    service: str = "knowledge-brain"
    llm_provider: str
    embedding_provider: str
    vector_store: VectorStoreStatus


class KnowledgeStatsResponse(BaseModel):
    scraped_articles_count: int
    chunked_articles_count: int
    indexed_articles_count: int
    indexed_chunks_count: int
    feedback_count: int


class FeedbackSubmissionRequest(BaseModel):
    question: str = Field(min_length=1)
    generated_answer: str = Field(min_length=1)
    expert_correction: str = Field(min_length=1)
    citations: list[SourceCitation] = Field(default_factory=list)
    approved_by_expert: bool = False
    notes: str | None = None


class FeedbackRecord(BaseModel):
    feedback_id: str
    question: str
    generated_answer: str
    expert_correction: str
    citations: list[SourceCitation] = Field(default_factory=list)
    approved_by_expert: bool = False
    status: Literal["pending_review", "expert_approved"] = "pending_review"
    trusted_for_retrieval: bool = False
    notes: str | None = None
    created_at: datetime
