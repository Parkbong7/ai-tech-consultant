from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field, field_validator, model_validator

RequirementPriority = Literal["must_have", "should_have", "nice_to_have"]
SupportedStatus = Literal["supported", "partially_supported", "unsupported", "unknown"]
ScopeWorkType = Literal["configuration", "custom_development"]
ComplexityLevel = Literal["low", "medium", "high"]
ConfidenceLevel = Literal["high", "medium", "low"]
ApprovalStatus = Literal[
    "pending_human_approval",
    "approved",
    "changes_requested",
    "rejected",
]
ProposalDecisionType = Literal["approved", "changes_requested", "rejected"]
RequirementChangeStatus = Literal["unchanged", "modified", "newly_added", "removed"]
ScopeChangeCoverage = Literal[
    "already_covered",
    "additional_configuration",
    "additional_custom_development",
    "out_of_scope",
]
EstimateChangeAction = Literal["unchanged", "updated", "added", "removed", "out_of_scope"]


class MeetingTranscriptInput(BaseModel):
    """Input payload representing a client discovery meeting transcript."""

    meeting_id: str = Field(min_length=1)
    client_name: str = Field(min_length=1)
    meeting_title: str = Field(min_length=1)
    meeting_date: str | None = None
    participants: list[str] = Field(default_factory=list)
    transcript_text: str = Field(min_length=1)
    notes: str | None = None

    @field_validator("meeting_id", "client_name", "meeting_title", "transcript_text")
    @classmethod
    def must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be blank.")
        return cleaned


class ExtractedRequirement(BaseModel):
    """Individual requirement extracted from a meeting transcript."""

    requirement_id: str
    title: str
    description: str
    priority: RequirementPriority
    category: str = "general"
    assumptions: list[str] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)
    speaker_evidence: str | None = None


class RequirementAnalysisResult(BaseModel):
    """Structured output produced by RequirementAnalystAgent."""

    meeting_id: str
    client_name: str
    meeting_title: str
    original_transcript: str
    summary: str
    requirements: list[ExtractedRequirement] = Field(default_factory=list)
    global_assumptions: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)
    validation_fallback: bool = False
    fallback_reason: str | None = None
    provider: str
    model: str
    analyzed_at: datetime


class KnowledgeCitation(BaseModel):
    chunk_id: str
    article_id: str
    title: str
    source_url: str
    supporting_excerpt: str
    relevance_score: float


class ProductResearchFinding(BaseModel):
    requirement_id: str
    requirement_title: str
    supported_status: SupportedStatus
    evidence: str
    article_titles: list[str] = Field(default_factory=list)
    citations: list[KnowledgeCitation] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    validation_fallback: bool = False
    fallback_reason: str | None = None


class ScopeItem(BaseModel):
    scope_id: str
    requirement_id: str
    title: str
    work_type: ScopeWorkType
    description: str
    dependencies: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    exclusions: list[str] = Field(default_factory=list)


class DeveloperEstimate(BaseModel):
    scope_id: str
    min_hours: float = Field(ge=0.0)
    max_hours: float = Field(ge=0.0)
    complexity: ComplexityLevel
    confidence: ConfidenceLevel
    explanation: str
    uncertainties: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_hour_range(self) -> "DeveloperEstimate":
        if self.max_hours < self.min_hours:
            raise ValueError("max_hours must be greater than or equal to min_hours.")
        return self


class ScopeEstimationResult(BaseModel):
    scope_items: list[ScopeItem] = Field(default_factory=list)
    estimates: list[DeveloperEstimate] = Field(default_factory=list)
    total_min_hours: float = Field(default=0.0, ge=0.0)
    total_max_hours: float = Field(default=0.0, ge=0.0)
    configuration_min_hours: float = Field(default=0.0, ge=0.0)
    configuration_max_hours: float = Field(default=0.0, ge=0.0)
    custom_development_min_hours: float = Field(default=0.0, ge=0.0)
    custom_development_max_hours: float = Field(default=0.0, ge=0.0)
    assumptions: list[str] = Field(default_factory=list)
    exclusions: list[str] = Field(default_factory=list)
    validation_fallback: bool = False
    fallback_reason: str | None = None


class ClientProposal(BaseModel):
    proposal_id: str
    meeting_id: str
    client_name: str
    project_overview: str
    client_requirements: list[str] = Field(default_factory=list)
    existing_product_capabilities: list[str] = Field(default_factory=list)
    proposed_solution: str
    scope_of_work: list[str] = Field(default_factory=list)
    deliverables: list[str] = Field(default_factory=list)
    estimated_development_effort: str
    total_min_hours: float = Field(default=0.0, ge=0.0)
    total_max_hours: float = Field(default=0.0, ge=0.0)
    assumptions: list[str] = Field(default_factory=list)
    exclusions: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)
    citations: list[KnowledgeCitation] = Field(default_factory=list)
    approval_status: ApprovalStatus = "pending_human_approval"
    requires_human_approval: Literal[True] = True
    auto_send_enabled: Literal[False] = False
    validation_fallback: bool = False
    fallback_reason: str | None = None
    generated_at: datetime


class GenerateProposalResponse(BaseModel):
    meeting_id: str
    original_transcript: str
    extracted_requirements: RequirementAnalysisResult
    product_research: list[ProductResearchFinding] = Field(default_factory=list)
    scope_items: list[ScopeItem] = Field(default_factory=list)
    estimates: list[DeveloperEstimate] = Field(default_factory=list)
    proposal: ClientProposal


class FollowUpMeetingInput(BaseModel):
    """Input payload for analyzing a follow-up meeting against an existing proposal."""

    original_meeting_id: str = Field(min_length=1)
    original_proposal_id: str = Field(min_length=1)
    follow_up_meeting_id: str = Field(min_length=1)
    follow_up_transcript: str = Field(min_length=1)
    client_name: str | None = None
    meeting_title: str | None = None
    meeting_date: str | None = None
    participants: list[str] = Field(default_factory=list)
    notes: str | None = None

    @field_validator(
        "original_meeting_id",
        "original_proposal_id",
        "follow_up_meeting_id",
        "follow_up_transcript",
    )
    @classmethod
    def follow_up_must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be blank.")
        return cleaned


class RequirementComparisonItem(BaseModel):
    """Comparison status of a single requirement between initial scope and follow-up call."""

    requirement_key: str
    change_status: RequirementChangeStatus
    original_requirement_id: str | None = None
    follow_up_requirement_id: str | None = None
    title: str
    original_description: str | None = None
    updated_description: str | None = None
    priority: RequirementPriority
    reason: str
    speaker_evidence: str | None = None


class ScopeChangeItem(BaseModel):
    """Classified scope impact for a changed or newly introduced requirement."""

    change_id: str
    requirement_key: str
    original_requirement_id: str | None = None
    title: str
    change_status: RequirementChangeStatus
    coverage_status: ScopeChangeCoverage
    already_covered_by_original_scope: bool
    requires_additional_configuration: bool
    requires_additional_custom_development: bool
    out_of_scope: bool
    rationale: str
    out_of_scope_evidence: str | None = None
    affected_scope_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_out_of_scope_evidence(self) -> "ScopeChangeItem":
        if not self.rationale.strip():
            raise ValueError("rationale must be non-empty.")
        if self.coverage_status == "out_of_scope" or self.out_of_scope:
            if self.coverage_status != "out_of_scope" or not self.out_of_scope:
                raise ValueError("coverage_status and out_of_scope flag must agree.")
            if not self.out_of_scope_evidence or not self.out_of_scope_evidence.strip():
                raise ValueError(
                    "out_of_scope items must include explicit supporting evidence."
                )
        return self


class RevisedScopeItemEstimate(BaseModel):
    """Hour range delta comparing an original scope item against revised follow-up sizing."""

    scope_id: str
    requirement_key: str
    original_requirement_id: str | None = None
    title: str
    action: EstimateChangeAction
    work_type: ScopeWorkType | None = None
    original_min_hours: float = Field(ge=0.0)
    original_max_hours: float = Field(ge=0.0)
    revised_min_hours: float = Field(ge=0.0)
    revised_max_hours: float = Field(ge=0.0)
    delta_min_hours: float
    delta_max_hours: float
    complexity: ComplexityLevel
    confidence: ConfidenceLevel
    explanation: str
    uncertainties: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_hour_ranges(self) -> "RevisedScopeItemEstimate":
        if self.original_max_hours < self.original_min_hours:
            raise ValueError("original_max_hours must be >= original_min_hours.")
        if self.revised_max_hours < self.revised_min_hours:
            raise ValueError("revised_max_hours must be >= revised_min_hours.")
        return self


class RevisedEstimateSummary(BaseModel):
    """Deterministic hour totals comparing original and revised estimates."""

    items: list[RevisedScopeItemEstimate] = Field(default_factory=list)
    original_total_min_hours: float = Field(default=0.0, ge=0.0)
    original_total_max_hours: float = Field(default=0.0, ge=0.0)
    revised_total_min_hours: float = Field(default=0.0, ge=0.0)
    revised_total_max_hours: float = Field(default=0.0, ge=0.0)
    delta_min_hours: float = 0.0
    delta_max_hours: float = 0.0
    revised_configuration_min_hours: float = Field(default=0.0, ge=0.0)
    revised_configuration_max_hours: float = Field(default=0.0, ge=0.0)
    revised_custom_development_min_hours: float = Field(default=0.0, ge=0.0)
    revised_custom_development_max_hours: float = Field(default=0.0, ge=0.0)
    hour_change_summary: str
    validation_fallback: bool = False
    fallback_reason: str | None = None


class RevisedProposal(BaseModel):
    """Follow-up proposal revision always gated behind human approval."""

    proposal_id: str
    original_proposal_id: str
    original_meeting_id: str
    follow_up_meeting_id: str
    client_name: str
    change_summary: str
    original_scope: list[str] = Field(default_factory=list)
    added_requirements: list[str] = Field(default_factory=list)
    modified_requirements: list[str] = Field(default_factory=list)
    removed_requirements: list[str] = Field(default_factory=list)
    out_of_scope_items: list[str] = Field(default_factory=list)
    revised_estimates: RevisedEstimateSummary
    proposed_solution: str
    deliverables: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    exclusions: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)
    citations: list[KnowledgeCitation] = Field(default_factory=list)
    approval_status: ApprovalStatus = "pending_human_approval"
    requires_human_approval: Literal[True] = True
    auto_send_enabled: Literal[False] = False
    validation_fallback: bool = False
    fallback_reason: str | None = None
    generated_at: datetime


class FollowUpAnalysisResponse(BaseModel):
    """Complete response returned by POST /api/scope/analyze-follow-up."""

    original_meeting_id: str
    original_proposal_id: str
    follow_up_meeting_id: str
    follow_up_transcript: str
    requirement_comparisons: list[RequirementComparisonItem] = Field(default_factory=list)
    scope_changes: list[ScopeChangeItem] = Field(default_factory=list)
    product_research: list[ProductResearchFinding] = Field(default_factory=list)
    updated_estimates: RevisedEstimateSummary
    revised_proposal: RevisedProposal
    validation_fallback: bool = False
    fallback_reason: str | None = None


class ProposalDecisionRequest(BaseModel):
    """Explicit human review decision for a generated or revised proposal."""

    decision: ProposalDecisionType
    reviewer: str | None = None
    reviewer_notes: str | None = None

    @field_validator("reviewer", "reviewer_notes")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ProposalDecisionRecord(BaseModel):
    """Persisted audit record of a human proposal review decision; auto-sending stays disabled."""

    decision_id: str
    proposal_id: str
    approval_status: ApprovalStatus
    reviewer: str = "human_reviewer"
    reviewer_notes: str | None = None
    decided_at: datetime
    auto_send_enabled: Literal[False] = False


class SavedProposalSummary(BaseModel):
    """Lightweight summary of a persisted proposal in ProposalStore."""

    proposal_id: str
    meeting_id: str
    client_name: str
    meeting_title: str
    project_overview: str
    requirements_count: int
    total_min_hours: float
    total_max_hours: float
    approval_status: ApprovalStatus
    requires_human_approval: Literal[True] = True
    auto_send_enabled: Literal[False] = False
    latest_decision: ProposalDecisionRecord | None = None
    generated_at: datetime


class ProposalListResponse(BaseModel):
    """Read-only listing response returned by GET /api/scope/proposals."""

    total: int
    proposals: list[SavedProposalSummary] = Field(default_factory=list)
