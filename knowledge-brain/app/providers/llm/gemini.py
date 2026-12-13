import asyncio
import os

from app.core.config import DEFAULT_GEMINI_MODEL
from app.providers.llm.base import LLMProviderError

_RETRYABLE_STATUS_TOKENS = ("429", "resource_exhausted", "503", "unavailable", "rate limit")
_NON_RETRYABLE_QUOTA_TOKENS = ("requests per day", "perday", "daily", "plan and billing")


def _is_transient_gemini_error(exc: Exception) -> bool:
    text = f"{type(exc).__name__} {exc}".lower()
    if any(token in text for token in _NON_RETRYABLE_QUOTA_TOKENS):
        return False
    return any(token in text for token in _RETRYABLE_STATUS_TOKENS)


class GeminiLLMProvider:
    """Google Gemini adapter using google-genai with persistent client reuse and transient retry."""

    def __init__(
        self,
        api_key: str,
        *,
        model_name: str = DEFAULT_GEMINI_MODEL,
        max_retries: int = 2,
        timeout_seconds: float | None = None,
    ) -> None:
        self._api_key = api_key
        self._model_name = model_name
        self._max_retries = max(0, max_retries)
        env_timeout = os.getenv("GEMINI_TIMEOUT_SECONDS")
        self._timeout_seconds = (
            timeout_seconds
            if timeout_seconds is not None
            else (float(env_timeout) if env_timeout else 25.0)
        )
        self._client = None

    @property
    def provider_name(self) -> str:
        return "gemini"

    @property
    def model_name(self) -> str:
        return self._model_name

    def __repr__(self) -> str:
        return f"GeminiLLMProvider(model_name={self._model_name!r})"

    def _get_client(self):
        if self._client is None:
            from google import genai

            self._client = genai.Client(api_key=self._api_key)
        return self._client

    async def generate(self, prompt: str, *, system_prompt: str | None = None) -> str:
        if not self._api_key:
            raise LLMProviderError("GEMINI_API_KEY is not configured.")

        from google.genai import types

        client = self._get_client()
        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=0.1,
        )

        last_exc: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                response = await asyncio.wait_for(
                    client.aio.models.generate_content(
                        model=self._model_name,
                        contents=prompt,
                        config=config,
                    ),
                    timeout=self._timeout_seconds,
                )
                text = getattr(response, "text", None)
                if not text or not str(text).strip():
                    raise LLMProviderError("Gemini returned an empty response.")
                return str(text).strip()
            except LLMProviderError:
                raise
            except Exception as exc:
                last_exc = exc
                if attempt < self._max_retries and _is_transient_gemini_error(exc):
                    await asyncio.sleep(1.2 * (2**attempt))
                    continue
                safe_msg = (
                    str(exc).replace(self._api_key, "[REDACTED]") if self._api_key else str(exc)
                )
                raise LLMProviderError(
                    f"Gemini generation failed ({type(exc).__name__}): {safe_msg}"
                ) from exc

        assert last_exc is not None
        safe_msg = str(last_exc).replace(self._api_key, "[REDACTED]") if self._api_key else str(last_exc)
        raise LLMProviderError(
            f"Gemini generation failed ({type(last_exc).__name__}): {safe_msg}"
        ) from last_exc
