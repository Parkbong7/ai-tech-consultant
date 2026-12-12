from app.core.config import Settings, settings
from app.providers.base import LLMProvider, UnsupportedLLMProviderError
from app.providers.gemini_provider import GeminiLLMProvider
from app.providers.mock_provider import MockLLMProvider


def get_llm_provider(app_settings: Settings = settings) -> LLMProvider:
    provider = app_settings.llm_provider.strip().lower()
    if provider == "gemini":
        return GeminiLLMProvider(
            api_key=app_settings.gemini_api_key,
            model_name=app_settings.gemini_model,
        )
    if provider == "mock":
        return MockLLMProvider()
    if provider == "claude":
        raise UnsupportedLLMProviderError(
            "Claude provider is not implemented yet. Set LLM_PROVIDER=gemini or LLM_PROVIDER=mock."
        )
    raise UnsupportedLLMProviderError(f"Unsupported LLM_PROVIDER: {app_settings.llm_provider!r}")
