class MockEmbeddingProvider:
    """Lightweight fallback embedding provider for tests that do not load ML weights."""

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError("Mock embedding provider placeholder.")
