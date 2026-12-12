from typing import Protocol


class EmbeddingProvider(Protocol):
    """Interface for generating dense vector embeddings independently of LLM generation."""

    def embed_texts(self, texts: list[str]) -> list[list[float]]: ...
