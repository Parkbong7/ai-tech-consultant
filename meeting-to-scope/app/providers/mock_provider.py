import json
from typing import Any

from app.providers.base import LLMProviderError


class MockLLMProvider:
    """Zero-key deterministic provider for tests and offline verification."""

    def __init__(
        self,
        *,
        model_name: str = "mock-scope-v1",
        fixed_text: str | None = None,
        fixed_json: Any = None,
    ) -> None:
        self._model_name = model_name
        self._fixed_text = fixed_text
        self._fixed_json = fixed_json

    @property
    def provider_name(self) -> str:
        return "mock"

    @property
    def model_name(self) -> str:
        return self._model_name

    async def generate(self, prompt: str, *, system_prompt: str | None = None) -> str:
        if self._fixed_text is not None:
            return self._fixed_text
        return f"[mock-scope] {prompt}"

    async def generate_json(
        self,
        prompt: str,
        *,
        system_prompt: str | None = None,
        response_json_schema: dict[str, Any] | None = None,
        temperature: float = 0.1,
    ) -> Any:
        if self._fixed_json is not None:
            return self._fixed_json
        if self._fixed_text is not None:
            try:
                return json.loads(self._fixed_text)
            except json.JSONDecodeError as exc:
                raise LLMProviderError(f"MockLLMProvider invalid JSON: {exc}") from exc
        raise LLMProviderError("MockLLMProvider has no fixed JSON configured.")
