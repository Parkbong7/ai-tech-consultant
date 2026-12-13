from __future__ import annotations


class SentenceTransformerEmbeddingProvider:
    """Local sentence-transformers embedding provider (zero external API keys required)."""

    def __init__(self, model_name: str = "all-MiniLM-L6-v2", *, dimension: int = 384) -> None:
        self._model_name = model_name
        self._dimension = dimension
        self._model = None

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimension(self) -> int:
        return self._dimension

    def _get_model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            try:
                self._model = SentenceTransformer(self._model_name, local_files_only=True)
            except Exception:  # noqa: BLE001 - fall back to Hub if model weights are not cached locally
                self._model = SentenceTransformer(self._model_name)
            dim_getter = getattr(
                self._model,
                "get_embedding_dimension",
                getattr(self._model, "get_sentence_embedding_dimension", None),
            )
            detected_dim = dim_getter() if callable(dim_getter) else None
            if detected_dim is not None:
                self._dimension = int(detected_dim)
        return self._model

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._get_model()
        vectors = model.encode(texts, normalize_embeddings=True, convert_to_numpy=True)
        return [[float(x) for x in vec] for vec in vectors]

    def embed_query(self, text: str) -> list[float]:
        vectors = self.embed_texts([text])
        return vectors[0]
