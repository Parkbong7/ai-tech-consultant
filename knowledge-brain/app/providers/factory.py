from app.core.config import Settings, settings
from app.providers.embeddings.base import EmbeddingProvider
from app.providers.embeddings.mock import MockEmbeddingProvider
from app.providers.embeddings.sentence_transformer import SentenceTransformerEmbeddingProvider
from app.providers.llm.base import LLMProvider
from app.providers.llm.claude import ClaudeLLMProvider
from app.providers.llm.mock import MockLLMProvider


def get_llm_provider(app_settings: Settings = settings) -> LLMProvider:
    if app_settings.llm_provider == "claude":
        return ClaudeLLMProvider(api_key=app_settings.anthropic_api_key)
    return MockLLMProvider()


def get_embedding_provider(app_settings: Settings = settings) -> EmbeddingProvider:
    if app_settings.embedding_provider == "mock":
        return MockEmbeddingProvider()
    return SentenceTransformerEmbeddingProvider(model_name=app_settings.embedding_model_name)
