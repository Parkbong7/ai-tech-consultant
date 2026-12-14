import asyncio

from fastapi import APIRouter, HTTPException

from app.chatbot.service import RAGChatbotService
from app.core.config import Settings, settings
from app.learning.feedback_store import FeedbackStore
from app.providers.factory import get_llm_provider
from app.providers.llm.base import LLMProviderError
from app.retrieval.retriever import build_retriever, get_vector_store
from app.schemas.chat import (
    AskRequest,
    AskResponse,
    FeedbackRecord,
    FeedbackSubmissionRequest,
    KnowledgeHealthResponse,
    KnowledgeStatsResponse,
    VectorStoreStatus,
)
from app.schemas.retrieval import SearchRequest, SearchResponse

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])


def _build_chatbot_service(app_settings: Settings) -> RAGChatbotService:
    retriever = build_retriever(app_settings)
    llm_provider = get_llm_provider(app_settings)
    return RAGChatbotService(
        retriever=retriever,
        llm_provider=llm_provider,
        min_relevance_score=app_settings.rag_min_relevance_score,
        default_top_k=app_settings.retrieval_default_top_k,
    )


@router.post("/ask", response_model=AskResponse)
async def ask_knowledge_brain(payload: AskRequest) -> AskResponse:
    service = _build_chatbot_service(settings)
    try:
        return await service.ask(payload.question, top_k=payload.top_k)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LLMProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/search", response_model=SearchResponse)
async def search_knowledge_brain(payload: SearchRequest) -> SearchResponse:
    retriever = build_retriever(settings)
    try:
        return await asyncio.to_thread(retriever.search, payload.query, top_k=payload.top_k)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/health", response_model=KnowledgeHealthResponse)
def knowledge_health() -> KnowledgeHealthResponse:
    try:
        store = get_vector_store(settings)
        chunk_count = store.count()
        if settings.require_index and chunk_count == 0:
            vs_status = VectorStoreStatus(
                status="empty",
                collection=settings.chroma_collection_name,
                chunk_count=0,
                detail="Knowledge index is empty (0 chunks); set KNOWLEDGE_BRAIN_INDEX_ARCHIVE_URL or run ingestion.",
            )
            overall_status = "degraded"
        else:
            vs_status = VectorStoreStatus(
                status="ok",
                collection=settings.chroma_collection_name,
                chunk_count=chunk_count,
            )
            overall_status = "ok"
    except Exception as exc:  # noqa: BLE001
        vs_status = VectorStoreStatus(
            status="error",
            collection=settings.chroma_collection_name,
            chunk_count=0,
            detail=type(exc).__name__,
        )
        overall_status = "degraded"

    return KnowledgeHealthResponse(
        status=overall_status,
        llm_provider=settings.llm_provider,
        embedding_provider=settings.embedding_provider,
        vector_store=vs_status,
    )


@router.get("/stats", response_model=KnowledgeStatsResponse)
def knowledge_stats() -> KnowledgeStatsResponse:
    scraped_articles = (
        len([p for p in settings.processed_dir.glob("*.json") if p.is_file()])
        if settings.processed_dir.exists()
        else 0
    )
    chunked_articles = (
        len([p for p in settings.chunks_dir.glob("*.json") if p.is_file()])
        if settings.chunks_dir.exists()
        else 0
    )
    store = get_vector_store(settings)
    feedback_count = FeedbackStore(settings.feedback_file).count()
    return KnowledgeStatsResponse(
        scraped_articles_count=scraped_articles,
        chunked_articles_count=chunked_articles,
        indexed_articles_count=store.distinct_article_count(),
        indexed_chunks_count=store.count(),
        feedback_count=feedback_count,
    )


@router.post("/feedback", response_model=FeedbackRecord, status_code=201)
def submit_feedback(payload: FeedbackSubmissionRequest) -> FeedbackRecord:
    if (
        not payload.question.strip()
        or not payload.generated_answer.strip()
        or not payload.expert_correction.strip()
    ):
        raise HTTPException(
            status_code=400,
            detail="question, generated_answer, and expert_correction must not be blank.",
        )
    store = FeedbackStore(settings.feedback_file)
    return store.submit(payload)


@router.get("/feedback", response_model=list[FeedbackRecord])
def list_feedback() -> list[FeedbackRecord]:
    store = FeedbackStore(settings.feedback_file)
    return store.list_all()
