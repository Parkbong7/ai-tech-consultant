from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

from app.core.config import settings
from app.models.scope import KnowledgeCitation


class KnowledgeBrainError(RuntimeError):
    """Raised when the Knowledge Brain REST API returns an error or invalid payload."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        detail: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.detail = detail


class KnowledgeBrainTimeoutError(KnowledgeBrainError):
    """Raised when a Knowledge Brain request exceeds the configured timeout."""


class VectorStoreStatus(BaseModel):
    status: Literal["ok", "error"]
    collection: str
    chunk_count: int
    detail: str | None = None


class KnowledgeHealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    service: str = "knowledge-brain"
    llm_provider: str
    embedding_provider: str
    vector_store: VectorStoreStatus


class RetrievedChunk(BaseModel):
    chunk_id: str
    article_id: str
    title: str
    source_url: str
    chunk_index: int
    text: str
    score: float
    headings: list[str] = Field(default_factory=list)
    images: list[dict[str, Any]] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class SearchResponse(BaseModel):
    query: str
    top_k: int
    total_results: int
    results: list[RetrievedChunk] = Field(default_factory=list)


class AskResponse(BaseModel):
    question: str
    answer: str
    grounded: bool
    insufficient_evidence: bool
    provider: str
    model: str
    citations: list[KnowledgeCitation] = Field(default_factory=list)


class KnowledgeBrainClient:
    """Async httpx client consuming Knowledge Brain REST API endpoints."""

    def __init__(
        self,
        base_url: str | None = None,
        *,
        timeout_seconds: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = (base_url or settings.knowledge_brain_api_url).rstrip("/")
        self.timeout_seconds = (
            timeout_seconds
            if timeout_seconds is not None
            else settings.knowledge_brain_timeout_seconds
        )
        self.transport = transport

    async def _request_json(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{self.base_url}{path}"
        timeout = httpx.Timeout(self.timeout_seconds)
        try:
            async with httpx.AsyncClient(transport=self.transport, timeout=timeout) as client:
                response = await client.request(method, url, json=json_body)
        except httpx.TimeoutException as exc:
            raise KnowledgeBrainTimeoutError(
                f"Knowledge Brain request timed out after {self.timeout_seconds}s ({path})."
            ) from exc
        except httpx.HTTPError as exc:
            raise KnowledgeBrainError(
                f"Knowledge Brain request failed ({path}): {type(exc).__name__}"
            ) from exc

        if response.status_code >= 400:
            detail = response.text
            try:
                parsed = response.json()
                if isinstance(parsed, dict) and isinstance(parsed.get("detail"), str):
                    detail = parsed["detail"]
            except ValueError:
                pass
            raise KnowledgeBrainError(
                f"Knowledge Brain API error ({response.status_code}): {detail}",
                status_code=response.status_code,
                detail=detail,
            )

        try:
            return response.json()
        except ValueError as exc:
            raise KnowledgeBrainError(
                f"Knowledge Brain returned invalid JSON ({path}).",
                status_code=response.status_code,
            ) from exc

    async def health(self) -> KnowledgeHealthResponse:
        data = await self._request_json("GET", "/api/knowledge/health")
        return KnowledgeHealthResponse.model_validate(data)

    async def search(self, query: str, *, top_k: int = 5) -> SearchResponse:
        cleaned = query.strip()
        if not cleaned:
            raise KnowledgeBrainError("Search query must not be empty.")
        if top_k < 1:
            raise KnowledgeBrainError("top_k must be at least 1.")
        data = await self._request_json(
            "POST",
            "/api/knowledge/search",
            json_body={"query": cleaned, "top_k": top_k},
        )
        return SearchResponse.model_validate(data)

    async def ask(self, question: str, *, top_k: int = 5) -> AskResponse:
        cleaned = question.strip()
        if not cleaned:
            raise KnowledgeBrainError("Question must not be empty.")
        if top_k < 1:
            raise KnowledgeBrainError("top_k must be at least 1.")
        data = await self._request_json(
            "POST",
            "/api/knowledge/ask",
            json_body={"question": cleaned, "top_k": top_k},
        )
        return AskResponse.model_validate(data)
