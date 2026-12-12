from typing import Protocol


class LLMProvider(Protocol):
    """Interface for text/answer generation models."""

    async def generate(self, prompt: str, *, system_prompt: str | None = None) -> str: ...
