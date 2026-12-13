from functools import lru_cache

from app.core.config import Settings, settings
from app.providers.base import LLMProvider, UnsupportedLLMProviderError
from app.providers.gemini_provider import GeminiLLMProvider
from app.providers.mock_provider import MockLLMProvider


@lru_cache(maxsize=4)
def _cached_gemini_llm(api_key: str, model_name: str) -> GeminiLLMProvider:
    return GeminiLLMProvider(api_key=api_key, model_name=model_name)


def get_llm_provider(app_settings: Settings = settings) -> LLMProvider:
    provider = app_settings.llm_provider.strip().lower()
    if provider == "gemini":
        return _cached_gemini_llm(app_settings.gemini_api_key, app_settings.gemini_model)
    if provider == "mock":
        return MockLLMProvider()
    if provider == "claude":
        raise UnsupportedLLMProviderError(
            "Claude provider is not implemented yet. Set LLM_PROVIDER=gemini or LLM_PROVIDER=mock."
        )
    raise UnsupportedLLMProviderError(f"Unsupported LLM_PROVIDER: {app_settings.llm_provider!r}")
