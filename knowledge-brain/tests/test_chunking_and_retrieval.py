from datetime import datetime, timezone
import json
import math
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from app.core.config import Settings
from app.main import app
from app.processing.chunker import ArticleChunker, ChunkingConfig, load_all_chunks
from app.providers.embeddings.mock import MockEmbeddingProvider
from app.retrieval.indexer import EmbeddingCheckpointStore, VectorIndexer
from app.retrieval.retriever import SemanticRetriever
from app.retrieval.vector_store import ChromaVectorStore
from app.schemas.article import (
    ArticleHeading,
    ArticleImageReference,
    ProcessedArticle,
)
from app.schemas.retrieval import ArticleChunksDocument


def _sample_article(article_id: str, title: str, url: str, text: str) -> ProcessedArticle:
    return ProcessedArticle(
        article_id=article_id,
        source_url=url,
        title=title,
        main_text=text,
        headings=[
            ArticleHeading(level=1, text=title),
            ArticleHeading(level=2, text="Configuration Steps"),
        ],
        paragraphs=[text],
        lists=[],
        code_blocks=[],
        images=[
            ArticleImageReference(
                image_id="img001",
                article_id=article_id,
                source_url=url,
                image_url="https://cdn.example.test/screen.png",
                alt_text="Admin configuration screenshot",
            )
        ],
        last_modified=datetime(2026, 12, 1, tzinfo=timezone.utc),
        content_hash=f"hash-{article_id}",
        version=1,
        extracted_at=datetime(2026, 12, 2, tzinfo=timezone.utc),
    )


def test_chunk_creation_overlap_sentence_preservation_and_metadata(tmp_path: Path) -> None:
    processed_dir = tmp_path / "data" / "processed"
    chunks_dir = processed_dir / "chunks"
    processed_dir.mkdir(parents=True)

    text = (
        "First sentence explains domain setup at example.com in detail. "
        "Second sentence configures MX records for incoming mailboxes. "
        "Third sentence enables SPF and DKIM authentication for outbound email. "
        "Fourth sentence verifies webmail access inside the admin dashboard."
    )
    article = _sample_article(
        "art001",
        "Email Mailbox Setup",
        "https://docs.example.test/articles/email-setup",
        text,
    )
    (processed_dir / "art001.json").write_text(article.model_dump_json(indent=2), encoding="utf-8")

    chunker = ArticleChunker(ChunkingConfig(chunk_size=140, chunk_overlap=75))
    summary = chunker.chunk_processed_directory(processed_dir, chunks_dir)

    assert summary.articles_processed == 1
    assert summary.total_chunks >= 2

    saved_file = chunks_dir / "art001.json"
    assert saved_file.exists()
    doc = ArticleChunksDocument.model_validate(json.loads(saved_file.read_text(encoding="utf-8")))
    assert doc.chunk_count == len(doc.chunks)

    # Stable IDs and preserved metadata
    for idx, chunk in enumerate(doc.chunks):
        assert chunk.chunk_id == f"art001:chunk:{idx:04d}"
        assert chunk.article_id == "art001"
        assert chunk.title == "Email Mailbox Setup"
        assert chunk.source_url == "https://docs.example.test/articles/email-setup"
        assert chunk.headings == ["Email Mailbox Setup", "Configuration Steps"]
        assert chunk.chunk_index == idx
        assert len(chunk.images) == 1
        assert chunk.images[0].alt_text == "Admin configuration screenshot"
        # Sentences are not cut mid-word or mid-URL
        assert chunk.text.endswith(".")

    # Overlap preserves a full trailing sentence across consecutive chunks
    assert doc.chunks[0].text.split(". ")[-1].rstrip(".") in doc.chunks[1].text


def test_mock_embedding_dimensions_and_determinism() -> None:
    provider = MockEmbeddingProvider(dimension=384)
    v1 = provider.embed_texts(["Configure SMTP mailboxes and DNS MX records."])
    v2 = provider.embed_texts(["Configure SMTP mailboxes and DNS MX records."])
    assert len(v1) == 1
    assert len(v1[0]) == 384
    assert v1 == v2
    norm = math.sqrt(sum(x * x for x in v1[0]))
    assert abs(norm - 1.0) < 1e-6


def test_vector_persistence_deduplication_resumable_indexing_and_retrieval(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    processed_dir = data_dir / "processed"
    chunks_dir = processed_dir / "chunks"
    vectordb_dir = data_dir / "vectordb"
    sync_dir = data_dir / "sync"
    processed_dir.mkdir(parents=True)

    a1 = _sample_article(
        "art_email",
        "Email Accounts & MX Records",
        "https://docs.example.test/articles/email",
        "Create mailboxes in Domain Manager. Point MX records to hosting servers for delivery.",
    )
    a2 = _sample_article(
        "art_css",
        "Custom CSS Stylesheets",
        "https://docs.example.test/articles/css",
        "Add custom CSS overrides in Design Settings. Check brace matching in the live CSS editor.",
    )
    (processed_dir / "art_email.json").write_text(a1.model_dump_json(), encoding="utf-8")
    (processed_dir / "art_css.json").write_text(a2.model_dump_json(), encoding="utf-8")

    chunker = ArticleChunker(ChunkingConfig(chunk_size=500, chunk_overlap=100))
    chunker.chunk_processed_directory(processed_dir, chunks_dir)
    chunks = load_all_chunks(chunks_dir)
    assert len(chunks) == 2

    class FlakyEmbeddingProvider(MockEmbeddingProvider):
        def __init__(self) -> None:
            super().__init__(dimension=384)
            self.fail_on_css = True
            self.embed_calls: list[str] = []

        def embed_texts(self, texts: list[str]) -> list[list[float]]:
            self.embed_calls.extend(texts)
            if self.fail_on_css and any("Custom CSS" in t or "Design Settings" in t for t in texts):
                raise RuntimeError("Simulated embedding failure")
            return super().embed_texts(texts)

    provider = FlakyEmbeddingProvider()
    store = ChromaVectorStore(vectordb_dir, collection_name="test_chunks")
    checkpoint_store = EmbeddingCheckpointStore(sync_dir)
    indexer = VectorIndexer(
        embedding_provider=provider,
        vector_store=store,
        checkpoint_store=checkpoint_store,
        batch_size=2,
    )

    # First run: batch fails, falls back per-chunk -> email succeeds, css fails
    first_result = indexer.index_chunks(chunks)
    assert first_result.indexed_in_run == 1
    assert first_result.failed_count == 1
    assert "art_css:chunk:0000" in first_result.failed_chunks
    assert store.count() == 1

    # Resume after recovery: already-indexed chunk is skipped, only failed chunk is embedded
    provider.fail_on_css = False
    provider.embed_calls.clear()
    resumed_result = indexer.index_chunks(chunks)
    assert resumed_result.skipped_unchanged == 1
    assert resumed_result.indexed_in_run == 1
    assert resumed_result.failed_count == 0
    assert resumed_result.collection_count == 2
    assert len(provider.embed_calls) == 1

    # Re-run again: zero duplicates, zero re-embeddings
    provider.embed_calls.clear()
    third_result = indexer.index_chunks(chunks)
    assert third_result.skipped_unchanged == 2
    assert third_result.indexed_in_run == 0
    assert third_result.collection_count == 2
    assert provider.embed_calls == []

    # Simulate process restart with a fresh ChromaVectorStore instance pointing at same vectordb_dir
    restarted_store = ChromaVectorStore(vectordb_dir, collection_name="test_chunks")
    assert restarted_store.count() == 2

    retriever = SemanticRetriever(
        embedding_provider=MockEmbeddingProvider(dimension=384),
        vector_store=restarted_store,
        default_top_k=1,
    )
    search_res = retriever.search("How do I configure custom CSS overrides?", top_k=1)
    assert search_res.total_results == 1
    assert search_res.results[0].article_id == "art_css"
    assert search_res.results[0].title == "Custom CSS Stylesheets"
    assert search_res.results[0].source_url == "https://docs.example.test/articles/css"
    assert search_res.results[0].score > 0.0

    # Empty store never fabricates results
    empty_store = ChromaVectorStore(tmp_path / "empty_vectordb", collection_name="empty_col")
    empty_retriever = SemanticRetriever(
        embedding_provider=MockEmbeddingProvider(dimension=384),
        vector_store=empty_store,
    )
    empty_res = empty_retriever.search("anything", top_k=3)
    assert empty_res.total_results == 0
    assert empty_res.results == []


def test_retrieval_search_endpoint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data_dir = tmp_path / "data"
    processed_dir = data_dir / "processed"
    chunks_dir = processed_dir / "chunks"
    processed_dir.mkdir(parents=True)

    article = _sample_article(
        "art_k8s",
        "Member Import Guide",
        "https://docs.example.test/articles/import",
        "Import members using a formatted CSV spreadsheet with required email fields.",
    )
    (processed_dir / "art_k8s.json").write_text(article.model_dump_json(), encoding="utf-8")

    test_settings = Settings(
        data_dir=data_dir,
        embedding_provider="mock",
        chroma_collection_name="endpoint_test_chunks",
    )
    monkeypatch.setattr("app.api.routes.retrieval.settings", test_settings)

    client = TestClient(app)
    index_res = client.post("/api/v1/retrieval/index")
    assert index_res.status_code == 200
    assert index_res.json()["indexing"]["collection_count"] == 1

    search_res = client.post(
        "/api/v1/retrieval/search",
        json={"query": "CSV spreadsheet member import", "top_k": 2},
    )
    assert search_res.status_code == 200
    payload = search_res.json()
    assert payload["total_results"] == 1
    assert payload["results"][0]["title"] == "Member Import Guide"


def test_retriever_diversifies_top_k_chunks_across_articles(tmp_path: Path) -> None:
    store = ChromaVectorStore(tmp_path / "div_db", collection_name="div_col")
    emb = MockEmbeddingProvider(dimension=384)
    chunks_dir = tmp_path / "chunks"
    chunks_dir.mkdir(parents=True)

    a1 = _sample_article(
        "art_one",
        "Stripe Overview",
        "https://docs.example.test/stripe-overview",
        (
            "Stripe payment checkout setup allows credit card billing on directory sites. "
            "Stripe payment checkout setup handles recurring monthly plans automatically. "
            "Stripe payment checkout setup supports webhook notifications after payment."
        ),
    )
    a2 = _sample_article(
        "art_two",
        "Stripe Credentials Guide",
        "https://docs.example.test/stripe-creds",
        "Stripe payment checkout setup credentials API keys guide.",
    )
    doc1 = ArticleChunker(ChunkingConfig(chunk_size=90, chunk_overlap=0)).chunk_article(a1)
    doc2 = ArticleChunker(ChunkingConfig(chunk_size=120, chunk_overlap=0)).chunk_article(a2)
    chunks = [*doc1.chunks, *doc2.chunks]

    indexer = VectorIndexer(
        embedding_provider=emb,
        vector_store=store,
        checkpoint_store=EmbeddingCheckpointStore(tmp_path / "sync"),
    )
    indexer.index_chunks(chunks)

    retriever = SemanticRetriever(embedding_provider=emb, vector_store=store)
    res = retriever.search("Stripe payment checkout setup", top_k=3)
    article_ids = [item.article_id for item in res.results]
    assert article_ids.count("art_one") <= 2
    assert "art_two" in article_ids
