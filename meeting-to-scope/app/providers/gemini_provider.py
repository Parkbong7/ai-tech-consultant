import asyncio
import json
import re
from typing import Any

from app.core.config import DEFAULT_GEMINI_MODEL
from app.providers.base import LLMConfigurationError, LLMProviderError, LLMTimeoutError

_FENCE_RE = re.compile(r"^```(?:json)?\s*([\s\S]*?)\s*```$", re.IGNORECASE)


def _strip_code_fence(raw: str) -> str:
    trimmed = raw.strip()
    match = _FENCE_RE.match(trimmed)
    return match.group(1).strip() if match else trimmed


class GeminiLLMProvider:
    """Google Gemini adapter using google-genai with credentials loaded from .env."""

    def __init__(
        self,
        api_key: str,
        *,
        model_name: str = DEFAULT_GEMINI_MODEL,
        timeout_seconds: float = 30.0,
    ) -> None:
        self._api_key = api_key
        self._model_name = model_name
        self._timeout_seconds = timeout_seconds

    @property
    def provider_name(self) -> str:
        return "gemini"

    @property
    def model_name(self) -> str:
        return self._model_name

    def __repr__(self) -> str:
        return f"GeminiLLMProvider(model_name={self._model_name!r})"

    async def _call_gemini(
        self,
        prompt: str,
        *,
        system_prompt: str | None = None,
        response_mime_type: str | None = None,
        response_json_schema: dict[str, Any] | None = None,
        temperature: float = 0.1,
    ) -> str:
        if not self._api_key:
            raise LLMConfigurationError("GEMINI_API_KEY is not configured.")
        cleaned = prompt.strip()
        if not cleaned:
            raise LLMProviderError("Prompt must not be empty.")

        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=self._api_key)
            config_kwargs: dict[str, Any] = {
                "system_instruction": system_prompt,
                "temperature": temperature,
            }
            if response_mime_type:
                config_kwargs["response_mime_type"] = response_mime_type
            if response_json_schema:
                config_kwargs["response_json_schema"] = response_json_schema

            config = types.GenerateContentConfig(**config_kwargs)
            response = await asyncio.wait_for(
                client.aio.models.generate_content(
                    model=self._model_name,
                    contents=cleaned,
                    config=config,
                ),
                timeout=self._timeout_seconds,
            )
            text = getattr(response, "text", None)
            if not text or not str(text).strip():
                raise LLMProviderError("Gemini returned an empty response.")
            return str(text).strip()
        except TimeoutError as exc:
            raise LLMTimeoutError(
                f"Gemini request timed out after {self._timeout_seconds}s."
            ) from exc
        except LLMProviderError:
            raise
        except Exception as exc:
            safe_msg = str(exc).replace(self._api_key, "[REDACTED]") if self._api_key else str(exc)
            raise LLMProviderError(f"Gemini generation failed ({type(exc).__name__}): {safe_msg}") from exc

    async def generate(self, prompt: str, *, system_prompt: str | None = None) -> str:
        return await self._call_gemini(prompt, system_prompt=system_prompt)

    async def generate_json(
        self,
        prompt: str,
        *,
        system_prompt: str | None = None,
        response_json_schema: dict[str, Any] | None = None,
        temperature: float = 0.1,
    ) -> Any:
        raw = await self._call_gemini(
            prompt,
            system_prompt=system_prompt,
            response_mime_type="application/json",
            response_json_schema=response_json_schema,
            temperature=temperature,
        )
        try:
            return json.loads(_strip_code_fence(raw))
        except json.JSONDecodeError as exc:
            raise LLMProviderError(f"Gemini returned invalid JSON: {exc}") from exc
