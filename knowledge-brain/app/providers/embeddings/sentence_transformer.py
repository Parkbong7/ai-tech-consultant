class SentenceTransformerEmbeddingProvider:
    """Local sentence-transformers embedding provider placeholder (no external API key required)."""

    def __init__(self, model_name: str = "all-MiniLM-L6-v2") -> None:
        self.model_name = model_name

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError("Embedding generation will be implemented in the retrieval phase.")
