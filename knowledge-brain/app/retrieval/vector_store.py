import json
from pathlib import Path
from typing import Any

import chromadb

from app.schemas.retrieval import ArticleChunk, ChunkImageMetadata, RetrievedChunk


def _chunk_to_metadata(chunk: ArticleChunk) -> dict[str, Any]:
    return {
        "article_id": chunk.article_id,
        "title": chunk.title,
        "source_url": chunk.source_url,
        "chunk_index": chunk.chunk_index,
        "headings_json": json.dumps(chunk.headings),
        "images_json": json.dumps([img.model_dump(mode="json") for img in chunk.images]),
        "image_count": len(chunk.images),
        "chunk_hash": chunk.chunk_hash,
        "content_hash": chunk.content_hash,
        "version": chunk.version,
    }


def _metadata_to_retrieved(
    *,
    chunk_id: str,
    text: str,
    metadata: dict[str, Any],
    distance: float,
) -> RetrievedChunk:
    headings = json.loads(metadata.get("headings_json") or "[]")
    raw_images = json.loads(metadata.get("images_json") or "[]")
    images = [ChunkImageMetadata.model_validate(item) for item in raw_images]
    # Cosine distance in Chroma is in [0, 2]; convert to similarity score in [-1, 1] / [0, 1]
    score = round(max(0.0, 1.0 - float(distance)), 6)

    return RetrievedChunk(
        chunk_id=chunk_id,
        article_id=str(metadata["article_id"]),
        title=str(metadata["title"]),
        source_url=str(metadata["source_url"]),
        chunk_index=int(metadata["chunk_index"]),
        text=text,
        score=score,
        headings=headings,
        images=images,
        metadata={
            "chunk_hash": metadata.get("chunk_hash"),
            "content_hash": metadata.get("content_hash"),
            "version": metadata.get("version"),
            "image_count": metadata.get("image_count", len(images)),
            "headings": headings,
            "images": raw_images,
        },
    )


class ChromaVectorStore:
    """Persistent local ChromaDB vector store backed by data/vectordb/."""

    def __init__(
        self,
        persist_dir: Path,
        *,
        collection_name: str = "knowledge_chunks",
    ) -> None:
        self.persist_dir = Path(persist_dir)
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self.collection_name = collection_name
        self._client = chromadb.PersistentClient(path=str(self.persist_dir))
        self._collection = self._client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )
        self._cached_distinct_for_count: int | None = None
        self._cached_distinct_articles: int | None = None

    def count(self) -> int:
        return int(self._collection.count())

    def distinct_article_count(self) -> int:
        total = self.count()
        if total == 0:
            self._cached_distinct_for_count = 0
            self._cached_distinct_articles = 0
            return 0
        if (
            self._cached_distinct_articles is not None
            and self._cached_distinct_for_count == total
        ):
            return self._cached_distinct_articles
        raw = self._collection.get(include=["metadatas"])
        metadatas = raw.get("metadatas") or []
        article_ids = {str(meta["article_id"]) for meta in metadatas if meta and "article_id" in meta}
        distinct = len(article_ids)
        self._cached_distinct_for_count = total
        self._cached_distinct_articles = distinct
        return distinct

    def upsert_chunks(
        self,
        chunks: list[ArticleChunk],
        embeddings: list[list[float]],
    ) -> None:
        if len(chunks) != len(embeddings):
            raise ValueError("chunks and embeddings must have identical lengths.")
        if not chunks:
            return

        self._collection.upsert(
            ids=[chunk.chunk_id for chunk in chunks],
            embeddings=embeddings,
            documents=[chunk.text for chunk in chunks],
            metadatas=[_chunk_to_metadata(chunk) for chunk in chunks],
        )

    def delete_article(self, article_id: str) -> None:
        self._collection.delete(where={"article_id": article_id})

    def cleanup_stale_article_chunks(self, article_id: str, valid_chunk_ids: set[str]) -> int:
        existing = self._collection.get(where={"article_id": article_id}, include=[])
        existing_ids = existing.get("ids") or []
        stale_ids = [cid for cid in existing_ids if cid not in valid_chunk_ids]
        if stale_ids:
            self._collection.delete(ids=stale_ids)
        return len(stale_ids)

    def query(
        self,
        query_embedding: list[float],
        *,
        top_k: int = 5,
    ) -> list[RetrievedChunk]:
        total = self.count()
        if total == 0 or top_k <= 0:
            return []

        effective_k = min(top_k, total)
        raw = self._collection.query(
            query_embeddings=[query_embedding],
            n_results=effective_k,
            include=["documents", "metadatas", "distances"],
        )

        ids = (raw.get("ids") or [[]])[0]
        docs = (raw.get("documents") or [[]])[0]
        metas = (raw.get("metadatas") or [[]])[0]
        dists = (raw.get("distances") or [[]])[0]

        results: list[RetrievedChunk] = []
        for chunk_id, doc, meta, dist in zip(ids, docs, metas, dists):
            if meta is None or doc is None:
                continue
            results.append(
                _metadata_to_retrieved(
                    chunk_id=chunk_id,
                    text=doc,
                    metadata=meta,
                    distance=float(dist),
                )
            )
        return results
