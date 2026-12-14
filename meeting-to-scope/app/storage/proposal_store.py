from datetime import datetime, timezone
import json
from pathlib import Path
import re
from uuid import uuid4

from app.models.scope import (
    FollowUpAnalysisResponse,
    GenerateProposalResponse,
    ProposalDecisionRecord,
    ProposalDecisionRequest,
    SavedProposalSummary,
)

_SAFE_PROPOSAL_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class OriginalProposalNotFoundError(Exception):
    """Raised when the referenced original proposal cannot be located."""


class ProposalMeetingMismatchError(Exception):
    """Raised when the provided original_meeting_id does not match the stored proposal."""


class ProposalStore:
    """File-backed local JSON store for generated proposals, revisions, and human review decisions."""

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = Path(base_dir)
        self.follow_ups_dir = self.base_dir / "follow_ups"
        self.decisions_dir = self.base_dir / "decisions"

    def _validate_id(self, proposal_id: str) -> str:
        cleaned = proposal_id.strip()
        if not _SAFE_PROPOSAL_ID_RE.match(cleaned):
            raise OriginalProposalNotFoundError(f"Invalid proposal_id format: {proposal_id!r}")
        return cleaned

    def _path_for(self, proposal_id: str) -> Path:
        cleaned = self._validate_id(proposal_id)
        return self.base_dir / f"{cleaned}.json"

    def _follow_up_path_for(self, proposal_id: str) -> Path:
        cleaned = self._validate_id(proposal_id)
        return self.follow_ups_dir / f"{cleaned}.json"

    def _decisions_path_for(self, proposal_id: str) -> Path:
        cleaned = self._validate_id(proposal_id)
        return self.decisions_dir / f"{cleaned}.json"

    def save(self, record: GenerateProposalResponse) -> Path:
        """Persist a generated proposal response keyed by proposal_id."""
        target = self._path_for(record.proposal.proposal_id)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(record.model_dump_json(indent=2), encoding="utf-8")
        return target

    def save_follow_up(self, record: FollowUpAnalysisResponse) -> Path:
        """Persist a follow-up analysis response keyed by revised_proposal.proposal_id."""
        target = self._follow_up_path_for(record.revised_proposal.proposal_id)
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

    def get_follow_up(self, proposal_id: str) -> FollowUpAnalysisResponse | None:
        """Load a stored follow-up analysis by revised_proposal.proposal_id, or return None."""
        try:
            target = self._follow_up_path_for(proposal_id)
        except OriginalProposalNotFoundError:
            return None
        if not target.exists():
            return None
        raw = json.loads(target.read_text(encoding="utf-8"))
        return FollowUpAnalysisResponse.model_validate(raw)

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

    def list_decisions(self, proposal_id: str) -> list[ProposalDecisionRecord]:
        """List all persisted human review decisions for a baseline or revised proposal."""
        baseline = self.get(proposal_id)
        follow_up = self.get_follow_up(proposal_id)
        if baseline is None and follow_up is None:
            raise OriginalProposalNotFoundError(f"Proposal '{proposal_id}' was not found.")
        target = self._decisions_path_for(proposal_id)
        if not target.exists():
            return []
        raw = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            return []
        return [ProposalDecisionRecord.model_validate(item) for item in raw]

    def record_decision(
        self,
        proposal_id: str,
        request: ProposalDecisionRequest,
    ) -> ProposalDecisionRecord:
        """Persist a human review decision and update stored proposal approval_status (auto-send stays False)."""
        cleaned_id = self._validate_id(proposal_id)
        baseline = self.get(cleaned_id)
        follow_up = self.get_follow_up(cleaned_id) if baseline is None else None
        if baseline is None and follow_up is None:
            raise OriginalProposalNotFoundError(f"Proposal '{cleaned_id}' was not found.")

        decision = ProposalDecisionRecord(
            decision_id=f"DEC-{uuid4().hex[:8].upper()}",
            proposal_id=cleaned_id,
            approval_status=request.decision,
            reviewer=request.reviewer or "human_reviewer",
            reviewer_notes=request.reviewer_notes,
            decided_at=_utc_now(),
            auto_send_enabled=False,
        )

        if baseline is not None:
            updated_proposal = baseline.proposal.model_copy(
                update={
                    "approval_status": request.decision,
                    "requires_human_approval": True,
                    "auto_send_enabled": False,
                }
            )
            self.save(baseline.model_copy(update={"proposal": updated_proposal}))
        elif follow_up is not None:
            updated_revised = follow_up.revised_proposal.model_copy(
                update={
                    "approval_status": request.decision,
                    "requires_human_approval": True,
                    "auto_send_enabled": False,
                }
            )
            self.save_follow_up(follow_up.model_copy(update={"revised_proposal": updated_revised}))

        history_path = self._decisions_path_for(cleaned_id)
        history_path.parent.mkdir(parents=True, exist_ok=True)
        history: list[ProposalDecisionRecord] = []
        if history_path.exists():
            raw_hist = json.loads(history_path.read_text(encoding="utf-8"))
            if isinstance(raw_hist, list):
                history = [ProposalDecisionRecord.model_validate(item) for item in raw_hist]
        history.append(decision)
        history_path.write_text(
            json.dumps([item.model_dump(mode="json") for item in history], indent=2),
            encoding="utf-8",
        )
        return decision

    def ensure_seed_proposals(self, eval_dataset_path: Path | None = None) -> int:
        """Seed follow-up baseline proposal if proposal_store_dir is empty on an ephemeral filesystem."""
        dataset = eval_dataset_path or (
            Path(__file__).resolve().parents[3]
            / "tests"
            / "evals"
            / "datasets"
            / "meeting_to_scope_eval.json"
        )
        if not dataset.exists():
            return 0
        try:
            raw = json.loads(dataset.read_text(encoding="utf-8"))
            baseline = raw.get("baseline_proposal_for_followups")
            if not isinstance(baseline, dict):
                return 0
            record = GenerateProposalResponse.model_validate(baseline)
            if self.get(record.proposal.proposal_id) is None:
                self.save(record)
                return 1
        except Exception:  # noqa: BLE001 - seed fallback must not crash startup
            return 0
        return 0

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
                decisions = self.list_decisions(p.proposal_id)
                latest_decision = decisions[-1] if decisions else None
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
                        latest_decision=latest_decision,
                        generated_at=p.generated_at,
                    )
                )
            except Exception:  # noqa: BLE001
                continue
        summaries.sort(key=lambda item: item.generated_at, reverse=True)
        return summaries
