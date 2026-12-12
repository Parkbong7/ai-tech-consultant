from app.clients.knowledge_brain_client import KnowledgeBrainClient
from app.models.scope import ExtractedRequirement, ProductResearchFinding


class ProductResearcherAgent:
    """Phase 2 agent: validates extracted requirements against Knowledge Brain via REST API."""

    def __init__(self, knowledge_client: KnowledgeBrainClient) -> None:
        self.knowledge_client = knowledge_client

    async def research(
        self,
        requirements: list[ExtractedRequirement],
    ) -> list[ProductResearchFinding]:
        raise NotImplementedError("ProductResearcherAgent will be implemented in Phase 2.")
