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
