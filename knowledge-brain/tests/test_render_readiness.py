from pathlib import Path
import tarfile

from fastapi.testclient import TestClient
import httpx
import pytest

from app.core.config import Settings
from app.main import app
from app.providers.embeddings.onnx_minilm import OnnxMiniLMEmbeddingProvider
from app.providers.factory import get_embedding_provider
from app.retrieval.bootstrap import ensure_vector_index_ready


def test_onnx_minilm_provider_selection() -> None:
    s = Settings(embedding_provider="onnx-minilm", embedding_model_name="all-MiniLM-L6-v2")
    provider = get_embedding_provider(s)
    assert isinstance(provider, OnnxMiniLMEmbeddingProvider)
    assert provider.dimension == 384
    assert provider.embed_texts([]) == []


def test_bootstrap_extracts_valid_archive_and_skips_if_present(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_dir = tmp_path / "data"
    vectordb_dir = data_dir / "vectordb"
    src_dir = tmp_path / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "chroma.sqlite3").write_bytes(b"SQLITE_TEST_DATA")
    archive_path = tmp_path / "bundle.tar.gz"
    with tarfile.open(archive_path, "w:gz") as tf:
        tf.add(src_dir / "chroma.sqlite3", arcname="chroma.sqlite3")

    class _FakeStreamResp:
        def __init__(self, payload: bytes) -> None:
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def iter_bytes(self, chunk_size: int = 1024):
            yield self._payload

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    class _FakeClient:
        def __init__(self, **_kwargs) -> None:
            pass

        def stream(self, _method: str, _url: str):
            return _FakeStreamResp(archive_path.read_bytes())

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(httpx, "Client", _FakeClient)
    s = Settings(
        data_dir=data_dir,
        index_archive_url="https://example.test/bundle.tar.gz",
    )
    assert ensure_vector_index_ready(s) is True
    assert (vectordb_dir / "chroma.sqlite3").read_bytes() == b"SQLITE_TEST_DATA"

    # Subsequent check short-circuits without hitting network.
    s_no_url = Settings(data_dir=data_dir, index_archive_url="")
    assert ensure_vector_index_ready(s_no_url) is True


def test_require_index_reports_degraded_when_empty(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    empty_settings = Settings(
        data_dir=tmp_path / "data",
        embedding_provider="mock",
        require_index=True,
    )
    monkeypatch.setattr("app.api.routes.knowledge.settings", empty_settings)
    client = TestClient(app)
    res = client.get("/api/knowledge/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "degraded"
    assert body["vector_store"]["status"] == "empty"
    assert body["vector_store"]["chunk_count"] == 0
