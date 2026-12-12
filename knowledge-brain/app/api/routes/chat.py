from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/api/v1/chat", tags=["chat"])


@router.post("/ask")
def chat_placeholder() -> None:
    raise HTTPException(status_code=501, detail="Chatbot endpoint is not yet implemented.")
