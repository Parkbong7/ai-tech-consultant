from app.agents.follow_up_analyst import FollowUpAnalystAgent
from app.agents.product_researcher import ProductResearcherAgent
from app.agents.proposal_writer import ProposalWriterAgent
from app.agents.requirement_analyst import RequirementAnalystAgent
from app.agents.scope_estimator import ScopeEstimatorAgent
from app.clients.knowledge_brain_client import KnowledgeBrainClient
from app.models.scope import (
    ExtractedRequirement,
    FollowUpAnalysisResponse,
    FollowUpMeetingInput,
    GenerateProposalResponse,
    MeetingTranscriptInput,
)
from app.providers.base import LLMProvider
from app.storage.proposal_store import ProposalStore


class ScopeOrchestrator:
    """Coordinates the sequential 4-agent Meeting-to-Scope pipeline."""

    def __init__(
        self,
        *,
        requirement_analyst: RequirementAnalystAgent,
        product_researcher: ProductResearcherAgent,
        scope_estimator: ScopeEstimatorAgent,
        proposal_writer: ProposalWriterAgent,
    ) -> None:
        self.requirement_analyst = requirement_analyst
        self.product_researcher = product_researcher
        self.scope_estimator = scope_estimator
        self.proposal_writer = proposal_writer

    @classmethod
    def from_dependencies(
        cls,
        *,
        knowledge_client: KnowledgeBrainClient,
        llm_provider: LLMProvider,
        min_relevance_score: float = 0.25,
        top_k: int = 4,
    ) -> "ScopeOrchestrator":
        """Construct the default multi-agent pipeline from shared clients/providers."""
        return cls(
            requirement_analyst=RequirementAnalystAgent(llm_provider=llm_provider),
            product_researcher=ProductResearcherAgent(
                knowledge_client=knowledge_client,
                llm_provider=llm_provider,
                min_relevance_score=min_relevance_score,
                top_k=top_k,
            ),
            scope_estimator=ScopeEstimatorAgent(llm_provider=llm_provider),
            proposal_writer=ProposalWriterAgent(llm_provider=llm_provider),
        )

    async def generate_proposal(
        self,
        transcript_input: MeetingTranscriptInput,
    ) -> GenerateProposalResponse:
        """Execute Requirement Analyst -> Product Researcher -> Scope Estimator -> Proposal Writer."""
        extracted_requirements = await self.requirement_analyst.analyze(transcript_input)
        product_research = await self.product_researcher.research(
            extracted_requirements.requirements
        )
        estimation = await self.scope_estimator.estimate(
            extracted_requirements,
            product_research,
        )
        proposal = await self.proposal_writer.write(
            extracted_requirements,
            product_research,
            estimation,
        )

        return GenerateProposalResponse(
            meeting_id=transcript_input.meeting_id,
            original_transcript=transcript_input.transcript_text,
            extracted_requirements=extracted_requirements,
            product_research=product_research,
            scope_items=estimation.scope_items,
            estimates=estimation.estimates,
            proposal=proposal,
        )


class FollowUpOrchestrator:
    """Coordinates follow-up transcript comparison, KB research, scope deltas, and proposal revision."""

    def __init__(
        self,
        *,
        proposal_store: ProposalStore,
        follow_up_analyst: FollowUpAnalystAgent,
        product_researcher: ProductResearcherAgent,
    ) -> None:
        self.proposal_store = proposal_store
        self.follow_up_analyst = follow_up_analyst
        self.product_researcher = product_researcher

    @classmethod
    def from_dependencies(
        cls,
        *,
        proposal_store: ProposalStore,
        knowledge_client: KnowledgeBrainClient,
        llm_provider: LLMProvider,
        min_relevance_score: float = 0.25,
        top_k: int = 4,
    ) -> "FollowUpOrchestrator":
        """Construct the follow-up workflow reusing Knowledge Brain ProductResearcherAgent."""
        return cls(
            proposal_store=proposal_store,
            follow_up_analyst=FollowUpAnalystAgent(llm_provider=llm_provider),
            product_researcher=ProductResearcherAgent(
                knowledge_client=knowledge_client,
                llm_provider=llm_provider,
                min_relevance_score=min_relevance_score,
                top_k=top_k,
            ),
        )

    async def analyze_follow_up(
        self,
        follow_up_input: FollowUpMeetingInput,
    ) -> FollowUpAnalysisResponse:
        """Analyze follow-up changes against stored original proposal and build a gated revision."""
        original = self.proposal_store.get_for_follow_up(
            original_proposal_id=follow_up_input.original_proposal_id,
            original_meeting_id=follow_up_input.original_meeting_id,
        )

        comparisons, comp_fallback, comp_reason = await self.follow_up_analyst.compare_requirements(
            original,
            follow_up_input,
        )

        changed_for_research = [
            ExtractedRequirement(
                requirement_id=comp.requirement_key,
                title=comp.title,
                description=comp.updated_description or comp.title,
                priority=comp.priority,
                category="follow_up_change",
            )
            for comp in comparisons
            if comp.change_status in {"modified", "newly_added"}
        ]
        research_findings = await self.product_researcher.research(changed_for_research)

        scope_changes, estimate_summary = (
            await self.follow_up_analyst.assess_scope_changes_and_estimates(
                original=original,
                comparisons=comparisons,
                research_findings=research_findings,
            )
        )

        revised_proposal = await self.follow_up_analyst.write_revised_proposal(
            original=original,
            follow_up=follow_up_input,
            comparisons=comparisons,
            scope_changes=scope_changes,
            research_findings=research_findings,
            estimate_summary=estimate_summary,
        )

        any_fallback = (
            comp_fallback
            or estimate_summary.validation_fallback
            or revised_proposal.validation_fallback
        )
        fallback_reason = comp_reason or estimate_summary.fallback_reason or revised_proposal.fallback_reason

        return FollowUpAnalysisResponse(
            original_meeting_id=original.meeting_id,
            original_proposal_id=original.proposal.proposal_id,
            follow_up_meeting_id=follow_up_input.follow_up_meeting_id,
            follow_up_transcript=follow_up_input.follow_up_transcript,
            requirement_comparisons=comparisons,
            scope_changes=scope_changes,
            product_research=research_findings,
            updated_estimates=estimate_summary,
            revised_proposal=revised_proposal,
            validation_fallback=any_fallback,
            fallback_reason=fallback_reason,
        )
