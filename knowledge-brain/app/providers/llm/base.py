from typing import Protocol


class LLMProviderError(RuntimeError):
    """Raised when LLM generation fails or is misconfigured."""


class LLMProvider(Protocol):
    """Interface for text/answer generation models."""

    @property
    def provider_name(self) -> str: ...

    @property
    def model_name(self) -> str: ...

    async def generate(self, prompt: str, *, system_prompt: str | None = None) -> str: ...
