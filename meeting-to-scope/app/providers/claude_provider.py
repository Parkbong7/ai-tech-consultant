from typing import Any

from app.providers.base import UnsupportedLLMProviderError


class ClaudeLLMProvider:
    """Placeholder adapter for integrating Anthropic Claude later."""

    def __init__(self, api_key: str, *, model_name: str = "claude-sonnet-4-5") -> None:
        self._api_key = api_key
        self._model_name = model_name

    @property
    def provider_name(self) -> str:
        return "claude"

    @property
    def model_name(self) -> str:
        return self._model_name

    async def generate(self, prompt: str, *, system_prompt: str | None = None) -> str:
        raise UnsupportedLLMProviderError(
            "Claude LLM provider is not implemented yet in Meeting-to-Scope."
        )

    async def generate_json(
        self,
        prompt: str,
        *,
        system_prompt: str | None = None,
        response_json_schema: dict[str, Any] | None = None,
        temperature: float = 0.1,
    ) -> Any:
        raise UnsupportedLLMProviderError(
            "Claude LLM provider is not implemented yet in Meeting-to-Scope."
        )
