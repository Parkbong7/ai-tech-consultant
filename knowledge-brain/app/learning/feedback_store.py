from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import uuid4

from app.schemas.chat import FeedbackRecord, FeedbackSubmissionRequest


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class FeedbackStore:
    """Persists human/expert feedback locally without auto-promoting unverified claims to retrieval."""

    def __init__(self, feedback_file: Path) -> None:
        self.feedback_file = feedback_file

    def _load(self) -> list[FeedbackRecord]:
        if not self.feedback_file.exists():
            return []
        raw = json.loads(self.feedback_file.read_text(encoding="utf-8"))
        return [FeedbackRecord.model_validate(item) for item in raw]

    def _save(self, records: list[FeedbackRecord]) -> None:
        self.feedback_file.parent.mkdir(parents=True, exist_ok=True)
        self.feedback_file.write_text(
            json.dumps([r.model_dump(mode="json") for r in records], indent=2),
            encoding="utf-8",
        )

    def submit(self, payload: FeedbackSubmissionRequest) -> FeedbackRecord:
        records = self._load()
        record = FeedbackRecord(
            feedback_id=uuid4().hex[:12],
            question=payload.question.strip(),
            generated_answer=payload.generated_answer.strip(),
            expert_correction=payload.expert_correction.strip(),
            citations=payload.citations,
            approved_by_expert=payload.approved_by_expert,
            status="expert_approved" if payload.approved_by_expert else "pending_review",
            # Unverified or newly submitted feedback is never automatically treated as trusted retrieval knowledge.
            trusted_for_retrieval=False,
            notes=payload.notes,
            created_at=_utc_now(),
        )
        records.append(record)
        self._save(records)
        return record

    def list_all(self) -> list[FeedbackRecord]:
        return self._load()

    def count(self) -> int:
        return len(self._load())
