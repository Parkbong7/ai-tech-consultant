import argparse
import json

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
        matches: list[RetrievedChunk] = self.vector_store.query(
            query_embedding,
            top_k=effective_top_k,
        )
        return SearchResponse(
            query=cleaned,
            top_k=effective_top_k,
            total_results=len(matches),
            results=matches,
        )


def build_retriever(
    app_settings: Settings = settings,
    *,
    embedding_provider: EmbeddingProvider | None = None,
) -> SemanticRetriever:
    provider = embedding_provider or get_embedding_provider(app_settings)
    store = ChromaVectorStore(
        app_settings.vectordb_dir,
        collection_name=app_settings.chroma_collection_name,
    )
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
