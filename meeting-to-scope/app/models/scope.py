from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field, field_validator

RequirementPriority = Literal["must_have", "should_have", "nice_to_have"]
SupportedStatus = Literal["supported", "partial", "unsupported", "custom_build_required"]
ScopeWorkType = Literal["native_configuration", "custom_integration", "data_migration", "out_of_scope"]
ComplexityLevel = Literal["low", "medium", "high"]
ApprovalStatus = Literal[
    "pending_human_approval",
    "approved",
    "changes_requested",
    "rejected",
]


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
    supported_status: SupportedStatus
    findings: str
    citations: list[KnowledgeCitation] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)


class ScopeItem(BaseModel):
    scope_id: str
    requirement_id: str
    title: str
    work_type: ScopeWorkType
    description: str
    dependencies: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)


class DeveloperEstimate(BaseModel):
    scope_id: str
    min_hours: float = Field(ge=0.0)
    max_hours: float = Field(ge=0.0)
    complexity: ComplexityLevel
    rationale: str
    risks: list[str] = Field(default_factory=list)


class ClientProposal(BaseModel):
    proposal_id: str
    meeting_id: str
    client_name: str
    executive_summary: str
    scope_items: list[ScopeItem] = Field(default_factory=list)
    estimates: list[DeveloperEstimate] = Field(default_factory=list)
    total_min_hours: float = Field(default=0.0, ge=0.0)
    total_max_hours: float = Field(default=0.0, ge=0.0)
    assumptions: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)
    citations: list[KnowledgeCitation] = Field(default_factory=list)
    approval_status: ApprovalStatus = "pending_human_approval"
    auto_send_enabled: Literal[False] = False
