from app.models.scope import (
    DeveloperEstimate,
    ExtractedRequirement,
    ProductResearchFinding,
    ScopeItem,
)


class ScopeEstimatorAgent:
    """Phase 2 agent: translates researched requirements into scope items and developer hour ranges."""

    async def estimate(
        self,
        requirements: list[ExtractedRequirement],
        findings: list[ProductResearchFinding],
    ) -> tuple[list[ScopeItem], list[DeveloperEstimate]]:
        raise NotImplementedError("ScopeEstimatorAgent will be implemented in Phase 2.")
