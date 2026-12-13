from functools import lru_cache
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
    FollowUpAnalysisResponse,
    FollowUpMeetingInput,
    GenerateProposalResponse,
    MeetingTranscriptInput,
    ProposalDecisionRecord,
    ProposalDecisionRequest,
    ProposalListResponse,
    RequirementAnalysisResult,
)
from app.orchestrator import FollowUpOrchestrator, ScopeOrchestrator
from app.providers.base import (
    LLMConfigurationError,
    LLMProviderError,
    LLMTimeoutError,
    UnsupportedLLMProviderError,
)
from app.providers.factory import get_llm_provider
from app.storage.proposal_store import (
    OriginalProposalNotFoundError,
    ProposalMeetingMismatchError,
    ProposalStore,
)

router = APIRouter(tags=["meeting-to-scope"])


@lru_cache(maxsize=4)
def _cached_knowledge_client(base_url: str, timeout_seconds: float) -> KnowledgeBrainClient:
    return KnowledgeBrainClient(
        base_url=base_url,
        timeout_seconds=timeout_seconds,
    )


def get_knowledge_client() -> KnowledgeBrainClient:
    return _cached_knowledge_client(
        settings.knowledge_brain_api_url,
        settings.knowledge_brain_timeout_seconds,
    )


def get_requirement_analyst() -> RequirementAnalystAgent:
    return RequirementAnalystAgent(llm_provider=get_llm_provider(settings))


def get_scope_orchestrator() -> ScopeOrchestrator:
    return ScopeOrchestrator.from_dependencies(
        knowledge_client=get_knowledge_client(),
        llm_provider=get_llm_provider(settings),
    )


def get_proposal_store() -> ProposalStore:
    return ProposalStore(settings.proposal_store_dir)


def get_follow_up_orchestrator() -> FollowUpOrchestrator:
    return FollowUpOrchestrator.from_dependencies(
        proposal_store=get_proposal_store(),
        knowledge_client=get_knowledge_client(),
        llm_provider=get_llm_provider(settings),
    )


def _raise_for_upstream_error(exc: Exception, *, default_llm_detail: str) -> None:
    if isinstance(exc, (LLMConfigurationError, UnsupportedLLMProviderError)):
        raise HTTPException(
            status_code=503,
            detail="LLM provider is unavailable or not configured.",
        ) from exc
    if isinstance(exc, LLMTimeoutError):
        raise HTTPException(status_code=504, detail="LLM request timed out.") from exc
    if isinstance(exc, KnowledgeBrainTimeoutError):
        raise HTTPException(status_code=504, detail="Knowledge Brain request timed out.") from exc
    if isinstance(exc, KnowledgeBrainError):
        status = 502 if exc.status_code is not None and exc.status_code >= 500 else 503
        raise HTTPException(
            status_code=status,
            detail="Knowledge Brain service is unavailable or returned an error.",
        ) from exc
    if isinstance(exc, LLMProviderError):
        raise HTTPException(status_code=502, detail=default_llm_detail) from exc
    raise exc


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
    except Exception as exc:
        _raise_for_upstream_error(
            exc,
            default_llm_detail="LLM provider failed to process the transcript.",
        )


@router.post("/api/scope/generate-proposal", response_model=GenerateProposalResponse)
async def generate_proposal(payload: MeetingTranscriptInput) -> GenerateProposalResponse:
    try:
        orchestrator = get_scope_orchestrator()
        result = await orchestrator.generate_proposal(payload)
        get_proposal_store().save(result)
        return result
    except Exception as exc:
        _raise_for_upstream_error(
            exc,
            default_llm_detail="LLM provider failed during proposal generation.",
        )


@router.post("/api/scope/analyze-follow-up", response_model=FollowUpAnalysisResponse)
async def analyze_follow_up(payload: FollowUpMeetingInput) -> FollowUpAnalysisResponse:
    try:
        orchestrator = get_follow_up_orchestrator()
        result = await orchestrator.analyze_follow_up(payload)
        get_proposal_store().save_follow_up(result)
        return result
    except OriginalProposalNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ProposalMeetingMismatchError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        _raise_for_upstream_error(
            exc,
            default_llm_detail="LLM provider failed during follow-up analysis.",
        )


@router.get("/api/scope/proposals", response_model=ProposalListResponse)
async def list_saved_proposals() -> ProposalListResponse:
    summaries = get_proposal_store().list_summaries()
    return ProposalListResponse(total=len(summaries), proposals=summaries)


@router.get("/api/scope/proposals/{proposal_id}", response_model=GenerateProposalResponse)
async def get_saved_proposal(proposal_id: str) -> GenerateProposalResponse:
    stored = get_proposal_store().get(proposal_id)
    if stored is None:
        raise HTTPException(
            status_code=404,
            detail=f"Original proposal '{proposal_id}' was not found.",
        )
    return stored


@router.post("/api/scope/proposals/{proposal_id}/decision", response_model=ProposalDecisionRecord)
async def submit_proposal_decision(
    proposal_id: str,
    payload: ProposalDecisionRequest,
) -> ProposalDecisionRecord:
    try:
        return get_proposal_store().record_decision(proposal_id, payload)
    except OriginalProposalNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/api/scope/proposals/{proposal_id}/decisions", response_model=list[ProposalDecisionRecord])
async def list_proposal_decisions(proposal_id: str) -> list[ProposalDecisionRecord]:
    try:
        return get_proposal_store().list_decisions(proposal_id)
    except OriginalProposalNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
