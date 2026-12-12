from typing import Any

from fastapi import APIRouter, HTTPException

from app.agents.requirement_analyst import RequirementAnalystAgent
from app.clients.knowledge_brain_client import (
    KnowledgeBrainClient,
    KnowledgeBrainError,
    KnowledgeBrainTimeoutError,
)
from app.core.config import settings
from app.models.scope import (
    GenerateProposalResponse,
    MeetingTranscriptInput,
    RequirementAnalysisResult,
)
from app.orchestrator import ScopeOrchestrator
from app.providers.base import (
    LLMConfigurationError,
    LLMProviderError,
    LLMTimeoutError,
    UnsupportedLLMProviderError,
)
from app.providers.factory import get_llm_provider

router = APIRouter(tags=["meeting-to-scope"])


def get_knowledge_client() -> KnowledgeBrainClient:
    return KnowledgeBrainClient(
        base_url=settings.knowledge_brain_api_url,
        timeout_seconds=settings.knowledge_brain_timeout_seconds,
    )


def get_requirement_analyst() -> RequirementAnalystAgent:
    return RequirementAnalystAgent(llm_provider=get_llm_provider(settings))


def get_scope_orchestrator() -> ScopeOrchestrator:
    return ScopeOrchestrator.from_dependencies(
        knowledge_client=get_knowledge_client(),
        llm_provider=get_llm_provider(settings),
    )


@router.get("/health")
async def health() -> dict[str, Any]:
    client = get_knowledge_client()
    try:
        kb_health = await client.health()
        return {
            "status": "ok" if kb_health.status == "ok" else "degraded",
            "service": "meeting-to-scope",
            "knowledge_brain": {
                "reachable": True,
                "status": kb_health.status,
                "chunk_count": kb_health.vector_store.chunk_count,
            },
        }
    except KnowledgeBrainError:
        return {
            "status": "degraded",
            "service": "meeting-to-scope",
            "knowledge_brain": {
                "reachable": False,
                "status": "unreachable",
            },
        }


@router.post("/api/scope/analyze-requirements", response_model=RequirementAnalysisResult)
async def analyze_requirements(payload: MeetingTranscriptInput) -> RequirementAnalysisResult:
    try:
        analyst = get_requirement_analyst()
        return await analyst.analyze(payload)
    except (LLMConfigurationError, UnsupportedLLMProviderError) as exc:
        raise HTTPException(
            status_code=503,
            detail="LLM provider is unavailable or not configured.",
        ) from exc
    except LLMTimeoutError as exc:
        raise HTTPException(status_code=504, detail="LLM request timed out.") from exc
    except LLMProviderError as exc:
        raise HTTPException(
            status_code=502,
            detail="LLM provider failed to process the transcript.",
        ) from exc


@router.post("/api/scope/generate-proposal", response_model=GenerateProposalResponse)
async def generate_proposal(payload: MeetingTranscriptInput) -> GenerateProposalResponse:
    try:
        orchestrator = get_scope_orchestrator()
        return await orchestrator.generate_proposal(payload)
    except (LLMConfigurationError, UnsupportedLLMProviderError) as exc:
        raise HTTPException(
            status_code=503,
            detail="LLM provider is unavailable or not configured.",
        ) from exc
    except LLMTimeoutError as exc:
        raise HTTPException(status_code=504, detail="LLM request timed out.") from exc
    except KnowledgeBrainTimeoutError as exc:
        raise HTTPException(status_code=504, detail="Knowledge Brain request timed out.") from exc
    except KnowledgeBrainError as exc:
        status = 502 if exc.status_code is not None and exc.status_code >= 500 else 503
        raise HTTPException(
            status_code=status,
            detail="Knowledge Brain service is unavailable or returned an error.",
        ) from exc
    except LLMProviderError as exc:
        raise HTTPException(
            status_code=502,
            detail="LLM provider failed during proposal generation.",
        ) from exc
