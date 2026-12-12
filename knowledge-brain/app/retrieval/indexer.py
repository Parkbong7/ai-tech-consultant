import argparse
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from app.core.config import Settings, settings
from app.processing.chunker import load_all_chunks, run_chunking
from app.providers.embeddings.base import EmbeddingProvider
from app.providers.factory import get_embedding_provider
from app.retrieval.vector_store import ChromaVectorStore
from app.schemas.retrieval import ArticleChunk, IndexingResult

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ChunkIndexEntry(BaseModel):
    chunk_id: str
    article_id: str
    chunk_hash: str
    model_name: str
    status: Literal["indexed", "failed"]
    error: str | None = None
    updated_at: datetime


class EmbeddingCheckpointState(BaseModel):
    entries: dict[str, ChunkIndexEntry] = Field(default_factory=dict)


class EmbeddingCheckpointStore:
    """Persists per-chunk embedding status so failed chunks can resume without duplicate work."""

    def __init__(self, sync_dir: Path) -> None:
        self.path = sync_dir / "embedding_checkpoint.json"

    def load(self) -> EmbeddingCheckpointState:
        if not self.path.exists():
            return EmbeddingCheckpointState()
        return EmbeddingCheckpointState.model_validate(
            json.loads(self.path.read_text(encoding="utf-8"))
        )

    def save(self, state: EmbeddingCheckpointState) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(state.model_dump_json(indent=2), encoding="utf-8")


class VectorIndexer:
    """Generates embeddings in batches and persists chunks to ChromaDB with resumable checkpoints."""

    def __init__(
        self,
        *,
        embedding_provider: EmbeddingProvider,
        vector_store: ChromaVectorStore,
        checkpoint_store: EmbeddingCheckpointStore,
        batch_size: int = 16,
    ) -> None:
        self.embedding_provider = embedding_provider
        self.vector_store = vector_store
        self.checkpoint_store = checkpoint_store
        self.batch_size = max(1, batch_size)

    def _is_already_indexed(self, chunk: ArticleChunk, state: EmbeddingCheckpointState) -> bool:
        entry = state.entries.get(chunk.chunk_id)
        if entry is None:
            return False
        return (
            entry.status == "indexed"
            and entry.chunk_hash == chunk.chunk_hash
            and entry.model_name == self.embedding_provider.model_name
        )

    def index_chunks(
        self,
        chunks: list[ArticleChunk],
        *,
        force_reindex: bool = False,
    ) -> IndexingResult:
        state = self.checkpoint_store.load()
        pending: list[ArticleChunk] = []
        skipped_unchanged = 0

        # Group valid chunk IDs per article to prune stale chunks if an article shrank
        article_valid_ids: dict[str, set[str]] = {}
        for chunk in chunks:
            article_valid_ids.setdefault(chunk.article_id, set()).add(chunk.chunk_id)
            if not force_reindex and self._is_already_indexed(chunk, state):
                skipped_unchanged += 1
            else:
                pending.append(chunk)

        for article_id, valid_ids in article_valid_ids.items():
            self.vector_store.cleanup_stale_article_chunks(article_id, valid_ids)

        indexed_in_run = 0
        failed_chunks: dict[str, str] = {}

        for start in range(0, len(pending), self.batch_size):
            batch = pending[start : start + self.batch_size]
            texts = [chunk.text for chunk in batch]
            try:
                embeddings = self.embedding_provider.embed_texts(texts)
                if len(embeddings) != len(batch):
                    raise ValueError(
                        f"Expected {len(batch)} embeddings, got {len(embeddings)}"
                    )
                self.vector_store.upsert_chunks(batch, embeddings)
                now = _utc_now()
                for chunk in batch:
                    state.entries[chunk.chunk_id] = ChunkIndexEntry(
                        chunk_id=chunk.chunk_id,
                        article_id=chunk.article_id,
                        chunk_hash=chunk.chunk_hash,
                        model_name=self.embedding_provider.model_name,
                        status="indexed",
                        error=None,
                        updated_at=now,
                    )
                indexed_in_run += len(batch)
            except Exception as batch_exc:  # noqa: BLE001 - isolate failing chunks within batch
                logger.warning(
                    "Batch embedding failed (%s); falling back to per-chunk isolation.",
                    batch_exc,
                )
                for chunk in batch:
                    try:
                        single_vec = self.embedding_provider.embed_texts([chunk.text])[0]
                        self.vector_store.upsert_chunks([chunk], [single_vec])
                        state.entries[chunk.chunk_id] = ChunkIndexEntry(
                            chunk_id=chunk.chunk_id,
                            article_id=chunk.article_id,
                            chunk_hash=chunk.chunk_hash,
                            model_name=self.embedding_provider.model_name,
                            status="indexed",
                            error=None,
                            updated_at=_utc_now(),
                        )
                        indexed_in_run += 1
                    except Exception as chunk_exc:  # noqa: BLE001
                        err_msg = str(chunk_exc)
                        failed_chunks[chunk.chunk_id] = err_msg
                        state.entries[chunk.chunk_id] = ChunkIndexEntry(
                            chunk_id=chunk.chunk_id,
                            article_id=chunk.article_id,
                            chunk_hash=chunk.chunk_hash,
                            model_name=self.embedding_provider.model_name,
                            status="failed",
                            error=err_msg,
                            updated_at=_utc_now(),
                        )
            finally:
                self.checkpoint_store.save(state)

        return IndexingResult(
            total_chunks=len(chunks),
            indexed_in_run=indexed_in_run,
            skipped_unchanged=skipped_unchanged,
            failed_count=len(failed_chunks),
            failed_chunks=failed_chunks,
            collection_count=self.vector_store.count(),
        )


def run_indexing(
    app_settings: Settings = settings,
    *,
    embedding_provider: EmbeddingProvider | None = None,
    force_reindex: bool = False,
) -> IndexingResult:
    chunks = load_all_chunks(app_settings.chunks_dir)
    provider = embedding_provider or get_embedding_provider(app_settings)
    vector_store = ChromaVectorStore(
        app_settings.vectordb_dir,
        collection_name=app_settings.chroma_collection_name,
    )
    checkpoint_store = EmbeddingCheckpointStore(app_settings.sync_dir)
    indexer = VectorIndexer(
        embedding_provider=provider,
        vector_store=vector_store,
        checkpoint_store=checkpoint_store,
        batch_size=app_settings.embedding_batch_size,
    )
    return indexer.index_chunks(chunks, force_reindex=force_reindex)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="Chunk processed articles and index embeddings in ChromaDB.")
    parser.add_argument("--chunk-size", type=int, default=settings.chunk_size)
    parser.add_argument("--chunk-overlap", type=int, default=settings.chunk_overlap)
    parser.add_argument("--force", action="store_true", help="Re-embed all chunks.")
    args = parser.parse_args()

    chunk_summary = run_chunking(
        settings,
        chunk_size=args.chunk_size,
        chunk_overlap=args.chunk_overlap,
    )
    index_result = run_indexing(settings, force_reindex=args.force)
    print(
        json.dumps(
            {
                "chunking": chunk_summary.model_dump(mode="json"),
                "indexing": index_result.model_dump(mode="json"),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
