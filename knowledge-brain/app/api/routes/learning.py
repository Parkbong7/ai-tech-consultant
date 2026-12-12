from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/api/v1/learning", tags=["learning"])


@router.post("/feedback")
def feedback_placeholder() -> None:
    raise HTTPException(status_code=501, detail="Learning feedback endpoint is not yet implemented.")
