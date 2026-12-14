import gc
from pathlib import Path
import tarfile

from chromadb.api.client import SharedSystemClient
from fastapi.testclient import TestClient
import httpx
import pytest

from app.core.config import Settings
from app.main import app
from app.providers.embeddings.onnx_minilm import OnnxMiniLMEmbeddingProvider
from app.providers.factory import get_embedding_provider
from app.retrieval.bootstrap import ensure_vector_index_ready, get_sqlite_chunk_count
from app.retrieval.retriever import clear_vector_store_cache, get_vector_store
from app.retrieval.vector_store import ChromaVectorStore
from app.schemas.retrieval import ArticleChunk


def _build_populated_vectordb_archive(tmp_path: Path, *, empty_archive: bool = False) -> Path:
    src_db = tmp_path / ("src_empty_db" if empty_archive else "src_pop_db")
    store = ChromaVectorStore(src_db, collection_name="knowledge_chunks")
    if not empty_archive:
        text = "Configure 301 redirects under Developer Hub."
        chunk = ArticleChunk(
            chunk_id="art-301:chunk:0000",
            article_id="art-301",
            title="301 Redirect Guide",
            source_url="https://support.brilliantdirectories.com/support/solutions/articles/1200000301",
            chunk_index=0,
            text=text,
            char_count=len(text),
            headings=["301 Redirects"],
            images=[],
            chunk_hash="hash-001",
            content_hash="content-001",
            version=1,
        )
        store.upsert_chunks([chunk], [[0.1] * 384])
        assert store.count() == 1
    del store
    SharedSystemClient.clear_system_cache()
    gc.collect()

    archive_path = tmp_path / ("empty_bundle.tar.gz" if empty_archive else "populated_bundle.tar.gz")
    with tarfile.open(archive_path, "w:gz") as tf:
        for item in sorted(src_db.rglob("*")):
            if item.is_file():
                tf.add(item, arcname=str(item.relative_to(src_db)).replace("\\", "/"))
    return archive_path


def _patch_archive_download(monkeypatch: pytest.MonkeyPatch, payload: bytes, *, status_code: int = 200) -> None:
    class _FakeStreamResp:
        def raise_for_status(self) -> None:
            if status_code >= 400:
                req = httpx.Request("GET", "https://example.test/bundle.tar.gz")
                resp = httpx.Response(status_code, request=req)
                raise httpx.HTTPStatusError(f"HTTP {status_code}", request=req, response=resp)

        def iter_bytes(self, chunk_size: int = 1024):
            yield payload

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    class _FakeClient:
        def __init__(self, **_kwargs) -> None:
            pass

        def stream(self, _method: str, _url: str):
            return _FakeStreamResp()

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(httpx, "Client", _FakeClient)


def test_onnx_minilm_provider_selection() -> None:
    s = Settings(embedding_provider="onnx-minilm", embedding_model_name="all-MiniLM-L6-v2")
    provider = get_embedding_provider(s)
    assert isinstance(provider, OnnxMiniLMEmbeddingProvider)
    assert provider.dimension == 384
    assert provider.embed_texts([]) == []


def test_bootstrap_replaces_existing_empty_chromadb_and_skips_when_populated(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    archive_path = _build_populated_vectordb_archive(tmp_path)
    data_dir = tmp_path / "data"
    vectordb_dir = data_dir / "vectordb"

    # Simulate pre-existing empty ChromaDB SQLite created before bootstrap ran.
    s = Settings(
        data_dir=data_dir,
        index_archive_url="https://example.test/bundle.tar.gz",
    )
    empty_store = get_vector_store(s)
    assert empty_store.count() == 0
    assert (vectordb_dir / "chroma.sqlite3").stat().st_size > 0
    assert get_sqlite_chunk_count(vectordb_dir / "chroma.sqlite3", "knowledge_chunks") == 0
    del empty_store
    SharedSystemClient.clear_system_cache()
    gc.collect()

    _patch_archive_download(monkeypatch, archive_path.read_bytes())
    assert ensure_vector_index_ready(s) is True

    # Cache must have been cleared so get_vector_store opens the restored 1-chunk collection.
    restored_store = get_vector_store(s)
    assert restored_store.count() == 1
    assert get_sqlite_chunk_count(vectordb_dir / "chroma.sqlite3", "knowledge_chunks") == 1
    del restored_store
    clear_vector_store_cache()
    SharedSystemClient.clear_system_cache()
    gc.collect()

    captured = capsys.readouterr().out
    assert "contains 0 chunks" in captured
    assert "Restored ChromaDB index into" in captured

    # Subsequent check with empty URL short-circuits because chunks > 0.
    s_no_url = Settings(data_dir=data_dir, index_archive_url="")
    assert ensure_vector_index_ready(s_no_url) is True


def test_lifespan_restores_index_before_accepting_requests(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    archive_path = _build_populated_vectordb_archive(tmp_path)
    _patch_archive_download(monkeypatch, archive_path.read_bytes())

    data_dir = tmp_path / "lifespan_data"
    lifespan_settings = Settings(
        data_dir=data_dir,
        embedding_provider="mock",
        index_archive_url="https://example.test/bundle.tar.gz",
        require_index=True,
    )
    clear_vector_store_cache()
    SharedSystemClient.clear_system_cache()
    monkeypatch.setenv("KNOWLEDGE_BRAIN_SKIP_WARMUP", "0")
    monkeypatch.setattr("app.main.settings", lifespan_settings)
    monkeypatch.setattr("app.api.routes.knowledge.settings", lifespan_settings)

    with TestClient(app) as client:
        health = client.get("/api/knowledge/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"
        assert health.json()["vector_store"]["chunk_count"] == 1

        stats = client.get("/api/knowledge/stats")
        assert stats.status_code == 200
        assert stats.json()["indexed_chunks_count"] == 1

    clear_vector_store_cache()
    SharedSystemClient.clear_system_cache()


def test_failed_restoration_and_require_index_degraded_status(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # 1) HTTP failure returns False cleanly without crashing startup.
    _patch_archive_download(monkeypatch, b"", status_code=404)
    s_http_fail = Settings(
        data_dir=tmp_path / "fail_http_data",
        embedding_provider="mock",
        index_archive_url="https://example.test/missing.tar.gz",
        require_index=True,
    )
    assert ensure_vector_index_ready(s_http_fail) is False
    assert "ERROR restoring ChromaDB index" in capsys.readouterr().out

    # 2) Archive containing 0 chunks is rejected cleanly.
    empty_archive = _build_populated_vectordb_archive(tmp_path, empty_archive=True)
    _patch_archive_download(monkeypatch, empty_archive.read_bytes(), status_code=200)
    s_empty_archive = Settings(
        data_dir=tmp_path / "fail_empty_archive_data",
        embedding_provider="mock",
        index_archive_url="https://example.test/empty.tar.gz",
        require_index=True,
    )
    assert ensure_vector_index_ready(s_empty_archive) is False
    assert "contains 0 chunks" in capsys.readouterr().out

    # 3) Health check continues reporting degraded/empty when require_index=True and DB has 0 chunks.
    clear_vector_store_cache()
    SharedSystemClient.clear_system_cache()
    monkeypatch.setattr("app.api.routes.knowledge.settings", s_http_fail)
    client = TestClient(app)
    res = client.get("/api/knowledge/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "degraded"
    assert body["vector_store"]["status"] == "empty"
    assert body["vector_store"]["chunk_count"] == 0
    clear_vector_store_cache()
    SharedSystemClient.clear_system_cache()
