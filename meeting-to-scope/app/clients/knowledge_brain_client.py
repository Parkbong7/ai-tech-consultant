import httpx

from app.core.config import settings


class KnowledgeBrainClient:
    """HTTP client stub for consuming Knowledge Brain REST API."""

    def __init__(self, base_url: str | None = None) -> None:
        self.base_url = (base_url or settings.knowledge_brain_api_url).rstrip("/")

    async def health(self) -> bool:
        async with httpx.AsyncClient() as client:
            response = await client.get(f"{self.base_url}/health")
            return response.status_code == 200
