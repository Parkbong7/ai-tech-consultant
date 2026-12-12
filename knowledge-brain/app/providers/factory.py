from app.core.config import settings
from app.providers.embeddings.base import EmbeddingProvider
from app.providers.embeddings.mock import MockEmbeddingProvider
from app.providers.embeddings.sentence_transformer import SentenceTransformerEmbeddingProvider
from app.providers.llm.base import LLMProvider
from app.providers.llm.claude import ClaudeLLMProvider
from app.providers.llm.mock import MockLLMProvider


def get_llm_provider() -> LLMProvider:
    if settings.llm_provider == "claude":
        return ClaudeLLMProvider(api_key=settings.anthropic_api_key)
    return MockLLMProvider()


def get_embedding_provider() -> EmbeddingProvider:
    if settings.embedding_provider == "mock":
        return MockEmbeddingProvider()
    return SentenceTransformerEmbeddingProvider(model_name=settings.embedding_model_name)
