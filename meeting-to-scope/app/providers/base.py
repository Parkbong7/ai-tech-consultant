from typing import Any, Protocol


class LLMProviderError(RuntimeError):
    """Raised when an LLM call fails or returns unusable output."""


class LLMConfigurationError(LLMProviderError):
    """Raised when required LLM credentials are missing."""


class UnsupportedLLMProviderError(LLMProviderError):
    """Raised when an unimplemented or unknown LLM provider is selected."""


class LLMTimeoutError(LLMProviderError):
    """Raised when an LLM request times out."""


class LLMProvider(Protocol):
    @property
    def provider_name(self) -> str: ...

    @property
    def model_name(self) -> str: ...

    async def generate(self, prompt: str, *, system_prompt: str | None = None) -> str: ...

    async def generate_json(
        self,
        prompt: str,
        *,
        system_prompt: str | None = None,
        response_json_schema: dict[str, Any] | None = None,
        temperature: float = 0.1,
    ) -> Any: ...
