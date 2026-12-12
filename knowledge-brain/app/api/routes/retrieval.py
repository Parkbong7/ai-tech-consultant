from fastapi import APIRouter, HTTPException

from app.core.config import settings
from app.processing.chunker import run_chunking
from app.retrieval.indexer import run_indexing
from app.retrieval.retriever import build_retriever
from app.schemas.retrieval import (
    ChunkingSummary,
    IndexingResult,
    SearchRequest,
    SearchResponse,
)

router = APIRouter(prefix="/api/v1/retrieval", tags=["retrieval"])


@router.post("/index")
def chunk_and_index(force: bool = False) -> dict[str, object]:
    chunk_summary: ChunkingSummary = run_chunking(settings)
    index_result: IndexingResult = run_indexing(settings, force_reindex=force)
    return {
        "chunking": chunk_summary.model_dump(mode="json"),
        "indexing": index_result.model_dump(mode="json"),
    }


@router.post("/search", response_model=SearchResponse)
def semantic_search(payload: SearchRequest) -> SearchResponse:
    retriever = build_retriever(settings)
    try:
        return retriever.search(payload.query, top_k=payload.top_k)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
