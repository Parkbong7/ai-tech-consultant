from app.models.scope import (
    ClientProposal,
    DeveloperEstimate,
    ProductResearchFinding,
    RequirementAnalysisResult,
    ScopeItem,
)


class ProposalWriterAgent:
    """Phase 2 agent: drafts client-facing proposals (approval always remains mandatory)."""

    async def write_proposal(
        self,
        analysis: RequirementAnalysisResult,
        findings: list[ProductResearchFinding],
        scope_items: list[ScopeItem],
        estimates: list[DeveloperEstimate],
    ) -> ClientProposal:
        raise NotImplementedError("ProposalWriterAgent will be implemented in Phase 2.")
