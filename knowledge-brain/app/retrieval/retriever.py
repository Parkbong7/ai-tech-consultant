import argparse
from functools import lru_cache
import gc
import json
from pathlib import Path

from app.core.config import Settings, settings
from app.providers.embeddings.base import EmbeddingProvider
from app.providers.factory import get_embedding_provider
from app.retrieval.vector_store import ChromaVectorStore
from app.schemas.retrieval import RetrievedChunk, SearchResponse


class SemanticRetriever:
    """Queries persistent ChromaDB embeddings without fabricating ungrounded sources."""

    def __init__(
        self,
        *,
        embedding_provider: EmbeddingProvider,
        vector_store: ChromaVectorStore,
        default_top_k: int = 5,
    ) -> None:
        self.embedding_provider = embedding_provider
        self.vector_store = vector_store
        self.default_top_k = default_top_k

    def search(self, query: str, *, top_k: int | None = None) -> SearchResponse:
        cleaned = query.strip()
        if not cleaned:
            raise ValueError("Search query must not be empty.")

        effective_top_k = top_k if top_k is not None else self.default_top_k
        if effective_top_k < 1:
            raise ValueError("top_k must be at least 1.")

        if self.vector_store.count() == 0:
            return SearchResponse(query=cleaned, top_k=effective_top_k, total_results=0, results=[])

        query_embedding = self.embedding_provider.embed_query(cleaned)
        candidate_top_k = (
            min(max(effective_top_k * 2, effective_top_k), 25)
            if effective_top_k > 1
            else effective_top_k
        )
        raw_matches: list[RetrievedChunk] = self.vector_store.query(
            query_embedding,
            top_k=candidate_top_k,
        )
        matches = self._diversify_by_article(
            raw_matches,
            top_k=effective_top_k,
            max_chunks_per_article=2,
        )
        return SearchResponse(
            query=cleaned,
            top_k=effective_top_k,
            total_results=len(matches),
            results=matches,
        )

    @staticmethod
    def _diversify_by_article(
        candidates: list[RetrievedChunk],
        *,
        top_k: int,
        max_chunks_per_article: int = 2,
    ) -> list[RetrievedChunk]:
        if len(candidates) <= top_k:
            return candidates
        selected: list[RetrievedChunk] = []
        overflow: list[RetrievedChunk] = []
        counts: dict[str, int] = {}
        for chunk in candidates:
            seen = counts.get(chunk.article_id, 0)
            if seen < max_chunks_per_article:
                selected.append(chunk)
                counts[chunk.article_id] = seen + 1
            else:
                overflow.append(chunk)
            if len(selected) == top_k:
                return selected
        for chunk in overflow:
            selected.append(chunk)
            if len(selected) == top_k:
                break
        return selected


@lru_cache(maxsize=4)
def _cached_vector_store(persist_dir_str: str, collection_name: str) -> ChromaVectorStore:
    return ChromaVectorStore(
        Path(persist_dir_str),
        collection_name=collection_name,
    )


def clear_vector_store_cache() -> None:
    """Clear cached ChromaVectorStore handles and release SQLite locks after replacing index files."""
    _cached_vector_store.cache_clear()
    try:
        from chromadb.api.client import SharedSystemClient

        for system in list(SharedSystemClient._identifier_to_system.values()):
            stop_fn = getattr(system, "stop", None)
            if callable(stop_fn):
                stop_fn()
        SharedSystemClient.clear_system_cache()
    except Exception:  # noqa: BLE001
        pass
    gc.collect()


def get_vector_store(app_settings: Settings = settings) -> ChromaVectorStore:
    return _cached_vector_store(
        str(Path(app_settings.vectordb_dir).resolve()),
        app_settings.chroma_collection_name,
    )


def build_retriever(
    app_settings: Settings = settings,
    *,
    embedding_provider: EmbeddingProvider | None = None,
) -> SemanticRetriever:
    provider = embedding_provider or get_embedding_provider(app_settings)
    store = get_vector_store(app_settings)
    return SemanticRetriever(
        embedding_provider=provider,
        vector_store=store,
        default_top_k=app_settings.retrieval_default_top_k,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a semantic search query against Knowledge Brain.")
    parser.add_argument("query", help="User question or search query.")
    parser.add_argument("--top-k", type=int, default=settings.retrieval_default_top_k)
    args = parser.parse_args()

    retriever = build_retriever(settings)
    response = retriever.search(args.query, top_k=args.top_k)
    print(response.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
