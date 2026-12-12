import json
from pathlib import Path
import re

from app.models.scope import GenerateProposalResponse, SavedProposalSummary

_SAFE_PROPOSAL_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


class OriginalProposalNotFoundError(Exception):
    """Raised when the referenced original proposal cannot be located."""


class ProposalMeetingMismatchError(Exception):
    """Raised when the provided original_meeting_id does not match the stored proposal."""


class ProposalStore:
    """File-backed local JSON store for generated Meeting-to-Scope proposals."""

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = Path(base_dir)

    def _path_for(self, proposal_id: str) -> Path:
        cleaned = proposal_id.strip()
        if not _SAFE_PROPOSAL_ID_RE.match(cleaned):
            raise OriginalProposalNotFoundError(f"Invalid proposal_id format: {proposal_id!r}")
        return self.base_dir / f"{cleaned}.json"

    def save(self, record: GenerateProposalResponse) -> Path:
        """Persist a generated proposal response keyed by proposal_id."""
        target = self._path_for(record.proposal.proposal_id)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(record.model_dump_json(indent=2), encoding="utf-8")
        return target

    def get(self, proposal_id: str) -> GenerateProposalResponse | None:
        """Load a stored proposal response by proposal_id, or return None if missing."""
        try:
            target = self._path_for(proposal_id)
        except OriginalProposalNotFoundError:
            return None
        if not target.exists():
            return None
        raw = json.loads(target.read_text(encoding="utf-8"))
        return GenerateProposalResponse.model_validate(raw)

    def get_for_follow_up(
        self,
        *,
        original_proposal_id: str,
        original_meeting_id: str,
    ) -> GenerateProposalResponse:
        """Retrieve a stored proposal and verify it belongs to the expected original meeting."""
        stored = self.get(original_proposal_id)
        if stored is None:
            raise OriginalProposalNotFoundError(
                f"Original proposal '{original_proposal_id}' was not found."
            )
        if stored.meeting_id != original_meeting_id:
            raise ProposalMeetingMismatchError(
                f"Original proposal '{original_proposal_id}' belongs to meeting '{stored.meeting_id}', not '{original_meeting_id}'."
            )
        return stored

    def list_summaries(self) -> list[SavedProposalSummary]:
        """List lightweight summaries of all persisted proposals sorted newest-first."""
        if not self.base_dir.exists():
            return []
        summaries: list[SavedProposalSummary] = []
        for json_file in sorted(self.base_dir.glob("*.json")):
            if not json_file.is_file():
                continue
            try:
                raw = json.loads(json_file.read_text(encoding="utf-8"))
                record = GenerateProposalResponse.model_validate(raw)
                p = record.proposal
                summaries.append(
                    SavedProposalSummary(
                        proposal_id=p.proposal_id,
                        meeting_id=record.meeting_id,
                        client_name=p.client_name,
                        meeting_title=record.extracted_requirements.meeting_title,
                        project_overview=p.project_overview,
                        requirements_count=len(record.extracted_requirements.requirements),
                        total_min_hours=p.total_min_hours,
                        total_max_hours=p.total_max_hours,
                        approval_status=p.approval_status,
                        generated_at=p.generated_at,
                    )
                )
            except Exception:  # noqa: BLE001
                continue
        summaries.sort(key=lambda item: item.generated_at, reverse=True)
        return summaries
