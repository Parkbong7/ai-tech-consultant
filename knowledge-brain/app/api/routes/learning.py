from fastapi import APIRouter, HTTPException

from app.core.config import settings
from app.learning.feedback_store import FeedbackStore
from app.schemas.chat import FeedbackRecord, FeedbackSubmissionRequest

router = APIRouter(prefix="/api/v1/learning", tags=["learning"])


@router.post("/feedback", response_model=FeedbackRecord, status_code=201)
def submit_learning_feedback(payload: FeedbackSubmissionRequest) -> FeedbackRecord:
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
