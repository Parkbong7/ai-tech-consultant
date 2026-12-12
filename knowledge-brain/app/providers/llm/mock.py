import re


class MockLLMProvider:
    """Zero-key deterministic LLM provider for local development and tests."""

    def __init__(self, *, model_name: str = "mock-grounded-v1") -> None:
        self._model_name = model_name

    @property
    def provider_name(self) -> str:
        return "mock"

    @property
    def model_name(self) -> str:
        return self._model_name

    async def generate(self, prompt: str, *, system_prompt: str | None = None) -> str:
        evidence_matches = re.findall(r"\[(\d+)\]\s+Title:\s*(.+?)\nURL:\s*(.+?)\nExcerpt:\s*(.+?)(?=\n\n\[|\n\nQuestion:|\Z)", prompt, flags=re.DOTALL)
        if not evidence_matches:
            return "The knowledge base does not contain enough information to answer this question."

        summary_lines = []
        for idx, title, _url, excerpt in evidence_matches[:3]:
            snippet = " ".join(excerpt.strip().split())
            if len(snippet) > 280:
                snippet = snippet[:277].rstrip() + "..."
            summary_lines.append(f"[{idx}] ({title.strip()}): {snippet}")
        return "Based on the retrieved documentation:\n" + "\n".join(summary_lines)
