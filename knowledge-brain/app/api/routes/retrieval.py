from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/api/v1/retrieval", tags=["retrieval"])


@router.post("/search")
def search_placeholder() -> None:
    raise HTTPException(status_code=501, detail="Retrieval endpoint is not yet implemented.")
