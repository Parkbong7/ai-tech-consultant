class MockLLMProvider:
    async def generate(self, prompt: str) -> str:
        return f"[mock-scope] {prompt}"
