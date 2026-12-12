from fastapi import APIRouter, HTTPException

from app.api.routes.knowledge import _build_chatbot_service
from app.core.config import settings
from app.providers.llm.base import LLMProviderError
from app.schemas.chat import AskRequest, AskResponse

router = APIRouter(prefix="/api/v1/chat", tags=["chat"])


@router.post("/ask", response_model=AskResponse)
async def chat_ask(payload: AskRequest) -> AskResponse:
    service = _build_chatbot_service(settings)
    try:
        return await service.ask(payload.question, top_k=payload.top_k)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LLMProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
