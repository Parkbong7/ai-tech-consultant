from app.providers.llm.base import LLMProviderError


class ClaudeLLMProvider:
    """Anthropic Claude adapter placeholder for answer generation once API access is available."""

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
        if not self._api_key:
            raise LLMProviderError("ANTHROPIC_API_KEY is not configured for Claude.")
        raise LLMProviderError(
            "Claude LLM adapter is a placeholder until Anthropic API access is enabled."
        )
