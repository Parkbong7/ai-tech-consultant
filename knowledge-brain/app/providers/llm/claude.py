class ClaudeLLMProvider:
    """Anthropic Claude adapter placeholder for answer generation once API access is available."""

    def __init__(self, api_key: str) -> None:
        self.api_key = api_key

    async def generate(self, prompt: str, *, system_prompt: str | None = None) -> str:
        raise NotImplementedError("Claude LLM integration will be implemented when API access is enabled.")
