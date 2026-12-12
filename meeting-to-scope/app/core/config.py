import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    port: int = int(os.getenv("MEETING_TO_SCOPE_PORT", "8003"))
    knowledge_brain_api_url: str = os.getenv("KNOWLEDGE_BRAIN_API_URL", "http://localhost:8001")
    llm_provider: str = os.getenv("LLM_PROVIDER", "mock")


settings = Settings()
