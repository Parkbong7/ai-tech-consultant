class MockLLMProvider:
    """Zero-key deterministic LLM provider for local development without API access."""

    async def generate(self, prompt: str, *, system_prompt: str | None = None) -> str:
        raise NotImplementedError("Mock LLM generation is reserved for chatbot/agent phases.")
