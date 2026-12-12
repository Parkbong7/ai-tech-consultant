from app.core.config import DEFAULT_GEMINI_MODEL
from app.providers.llm.base import LLMProviderError


class GeminiLLMProvider:
    """Google Gemini adapter using google-genai with credentials loaded from environment."""

    def __init__(self, api_key: str, *, model_name: str = DEFAULT_GEMINI_MODEL) -> None:
        self._api_key = api_key
        self._model_name = model_name

    @property
    def provider_name(self) -> str:
        return "gemini"

    @property
    def model_name(self) -> str:
        return self._model_name

    def __repr__(self) -> str:
        return f"GeminiLLMProvider(model_name={self._model_name!r})"

    async def generate(self, prompt: str, *, system_prompt: str | None = None) -> str:
        if not self._api_key:
            raise LLMProviderError("GEMINI_API_KEY is not configured.")

        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=self._api_key)
            config = types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=0.1,
            )
            response = await client.aio.models.generate_content(
                model=self._model_name,
                contents=prompt,
                config=config,
            )
            text = getattr(response, "text", None)
            if not text or not str(text).strip():
                raise LLMProviderError("Gemini returned an empty response.")
            return str(text).strip()
        except LLMProviderError:
            raise
        except Exception as exc:
            safe_msg = str(exc).replace(self._api_key, "[REDACTED]") if self._api_key else str(exc)
            raise LLMProviderError(f"Gemini generation failed ({type(exc).__name__}): {safe_msg}") from exc
