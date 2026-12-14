from __future__ import annotations


class OnnxMiniLMEmbeddingProvider:
    """PyTorch-free 384-dim all-MiniLM-L6-v2 embedder via Chroma's ONNXRuntime implementation."""

    def __init__(self, model_name: str = "all-MiniLM-L6-v2", *, dimension: int = 384) -> None:
        self._model_name = model_name
        self._dimension = dimension
        self._ef = None

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimension(self) -> int:
        return self._dimension

    def _get_ef(self):
        if self._ef is None:
            from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2

            self._ef = ONNXMiniLM_L6_V2()
        return self._ef

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        ef = self._get_ef()
        vectors = ef(texts)
        return [[float(x) for x in vec] for vec in vectors]

    def embed_query(self, text: str) -> list[float]:
        vectors = self.embed_texts([text])
        return vectors[0]
