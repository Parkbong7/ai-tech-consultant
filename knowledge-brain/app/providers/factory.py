from functools import lru_cache
import importlib.util

from app.core.config import Settings, settings
from app.providers.embeddings.base import EmbeddingProvider
from app.providers.embeddings.mock import MockEmbeddingProvider
from app.providers.embeddings.onnx_minilm import OnnxMiniLMEmbeddingProvider
from app.providers.embeddings.sentence_transformer import SentenceTransformerEmbeddingProvider
from app.providers.llm.base import LLMProvider
from app.providers.llm.claude import ClaudeLLMProvider
from app.providers.llm.gemini import GeminiLLMProvider
from app.providers.llm.mock import MockLLMProvider


@lru_cache(maxsize=4)
def _cached_gemini_llm(api_key: str, model_name: str) -> GeminiLLMProvider:
    return GeminiLLMProvider(api_key=api_key, model_name=model_name)


def get_llm_provider(app_settings: Settings = settings) -> LLMProvider:
    provider = app_settings.llm_provider.strip().lower()
    if provider == "gemini":
        return _cached_gemini_llm(app_settings.gemini_api_key, app_settings.gemini_model)
    if provider == "claude":
        return ClaudeLLMProvider(api_key=app_settings.anthropic_api_key)
    return MockLLMProvider()


@lru_cache(maxsize=4)
def _cached_sentence_transformer(model_name: str) -> SentenceTransformerEmbeddingProvider:
    return SentenceTransformerEmbeddingProvider(model_name=model_name)


@lru_cache(maxsize=4)
def _cached_onnx_minilm(model_name: str) -> OnnxMiniLMEmbeddingProvider:
    return OnnxMiniLMEmbeddingProvider(model_name=model_name)


def get_embedding_provider(app_settings: Settings = settings) -> EmbeddingProvider:
    provider = app_settings.embedding_provider.strip().lower()
    if provider == "mock":
        return MockEmbeddingProvider()
    if provider in {"onnx", "onnx-minilm", "onnx_minilm"}:
        return _cached_onnx_minilm(app_settings.embedding_model_name)
    if importlib.util.find_spec("sentence_transformers") is None:
        return _cached_onnx_minilm(app_settings.embedding_model_name)
    return _cached_sentence_transformer(app_settings.embedding_model_name)
