from app.agents.product_researcher import ProductResearcherAgent
from app.agents.proposal_writer import ProposalWriterAgent
from app.agents.requirement_analyst import RequirementAnalystAgent
from app.agents.scope_estimator import ScopeEstimatorAgent
from app.clients.knowledge_brain_client import KnowledgeBrainClient
from app.models.scope import GenerateProposalResponse, MeetingTranscriptInput
from app.providers.base import LLMProvider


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
