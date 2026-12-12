from datetime import datetime, timezone
import json
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from app.chatbot.service import INSUFFICIENT_EVIDENCE_MESSAGE
from app.core.config import Settings
from app.learning.feedback_store import FeedbackStore
from app.main import app
from app.processing.chunker import ArticleChunker, ChunkingConfig, load_all_chunks
from app.providers.embeddings.mock import MockEmbeddingProvider
from app.providers.factory import get_llm_provider
from app.providers.llm.base import LLMProviderError
from app.providers.llm.claude import ClaudeLLMProvider
from app.providers.llm.gemini import GeminiLLMProvider
from app.providers.llm.mock import MockLLMProvider
from app.retrieval.indexer import EmbeddingCheckpointStore, VectorIndexer
from app.retrieval.vector_store import ChromaVectorStore
from app.schemas.article import ArticleHeading, ProcessedArticle


def _seed_knowledge_base(tmp_path: Path) -> Settings:
    data_dir = tmp_path / "data"
    processed_dir = data_dir / "processed"
    chunks_dir = processed_dir / "chunks"
    vectordb_dir = data_dir / "vectordb"
    sync_dir = data_dir / "sync"
    processed_dir.mkdir(parents=True)

    articles = [
        ProcessedArticle(
            article_id="art_css",
            source_url="https://support.brilliantdirectories.com/support/solutions/articles/5000559709-css",
            title="How to Override and Edit Default CSS stylesheets",
            main_text=(
                "Go to Settings >> Design Settings and open the Custom CSS / HEAD tab. "
                "Add custom CSS rules in the Additional CSS editor without style tags and click Save Changes."
            ),
            headings=[ArticleHeading(level=1, text="How to Override and Edit Default CSS stylesheets")],
            paragraphs=["Add custom CSS rules in the Additional CSS editor."],
            lists=[],
            code_blocks=[],
            images=[],
            last_modified=datetime(2026, 12, 1, tzinfo=timezone.utc),
            content_hash="hash-css",
            version=1,
            extracted_at=datetime(2026, 12, 2, tzinfo=timezone.utc),
        ),
        ProcessedArticle(
            article_id="art_mail",
            source_url="https://support.brilliantdirectories.com/support/solutions/articles/5000558363-emails",
            title="Emails » Email Accounts",
            main_text=(
                "Email accounts are created in Settings > Domain Manager > Mailboxes. "
                "Point domain MX records to your hosting server to receive mail."
            ),
            headings=[ArticleHeading(level=1, text="Emails » Email Accounts")],
            paragraphs=["Email accounts are created in Settings > Domain Manager > Mailboxes."],
            lists=[],
            code_blocks=[],
            images=[],
            last_modified=datetime(2026, 12, 1, tzinfo=timezone.utc),
            content_hash="hash-mail",
            version=1,
            extracted_at=datetime(2026, 12, 2, tzinfo=timezone.utc),
        ),
    ]

    for art in articles:
        (processed_dir / f"{art.article_id}.json").write_text(
            art.model_dump_json(indent=2),
            encoding="utf-8",
        )

    chunker = ArticleChunker(ChunkingConfig(chunk_size=500, chunk_overlap=100))
    chunker.chunk_processed_directory(processed_dir, chunks_dir)
    chunks = load_all_chunks(chunks_dir)

    store = ChromaVectorStore(vectordb_dir, collection_name="test_kb")
    indexer = VectorIndexer(
        embedding_provider=MockEmbeddingProvider(dimension=384),
        vector_store=store,
        checkpoint_store=EmbeddingCheckpointStore(sync_dir),
    )
    indexer.index_chunks(chunks)

    return Settings(
        data_dir=data_dir,
        llm_provider="mock",
        embedding_provider="mock",
        chroma_collection_name="test_kb",
        rag_min_relevance_score=0.1,
    )


class _StubGeminiProvider:
    def __init__(self, reply: str | None = None, *, error: Exception | None = None) -> None:
        self._reply = reply
        self._error = error
        self.prompts_seen: list[str] = []

    @property
    def provider_name(self) -> str:
        return "gemini"

    @property
    def model_name(self) -> str:
        return "gemini-3.5-flash-lite"

    async def generate(self, prompt: str, *, system_prompt: str | None = None) -> str:
        self.prompts_seen.append(prompt)
        if self._error is not None:
            raise self._error
        assert self._reply is not None
        return self._reply


def test_grounded_ask_and_citation_correctness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    test_settings = _seed_knowledge_base(tmp_path)
    stub_llm = _StubGeminiProvider(
        reply="To override CSS, open Settings >> Design Settings -> Custom CSS / HEAD and edit Additional CSS [1]."
    )
    monkeypatch.setattr("app.api.routes.knowledge.settings", test_settings)
    monkeypatch.setattr("app.api.routes.knowledge.get_llm_provider", lambda _s: stub_llm)

    client = TestClient(app)
    res = client.post(
        "/api/knowledge/ask",
        json={"question": "Where do I add custom CSS rules?", "top_k": 2},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["grounded"] is True
    assert body["insufficient_evidence"] is False
    assert body["provider"] == "gemini"
    assert body["model"] == "gemini-3.5-flash-lite"
    assert "Additional CSS" in body["answer"]
    assert len(body["citations"]) >= 1

    top_citation = body["citations"][0]
    assert top_citation["title"] == "How to Override and Edit Default CSS stylesheets"
    assert top_citation["source_url"] == "https://support.brilliantdirectories.com/support/solutions/articles/5000559709-css"
    assert "Additional CSS" in top_citation["supporting_excerpt"]
    assert top_citation["relevance_score"] >= 0.1
    assert len(stub_llm.prompts_seen) == 1
    assert "Retrieved Evidence:" in stub_llm.prompts_seen[0]


def test_no_relevant_evidence_and_insufficient_evidence_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Empty vector store -> never invokes LLM, returns honest fallback
    empty_settings = Settings(
        data_dir=tmp_path / "empty_data",
        llm_provider="mock",
        embedding_provider="mock",
        chroma_collection_name="empty_kb",
    )
    stub_llm = _StubGeminiProvider(reply="Should not be called")
    monkeypatch.setattr("app.api.routes.knowledge.settings", empty_settings)
    monkeypatch.setattr("app.api.routes.knowledge.get_llm_provider", lambda _s: stub_llm)

    client = TestClient(app)
    empty_res = client.post("/api/knowledge/ask", json={"question": "How do I configure SSO?", "top_k": 3})
    assert empty_res.status_code == 200
    empty_body = empty_res.json()
    assert empty_body["grounded"] is False
    assert empty_body["insufficient_evidence"] is True
    assert empty_body["answer"] == INSUFFICIENT_EVIDENCE_MESSAGE
    assert empty_body["citations"] == []
    assert stub_llm.prompts_seen == []

    # 2. Seeded store with unrelated query below min_relevance_score threshold
    seeded_settings = _seed_knowledge_base(tmp_path)
    strict_settings = Settings(
        data_dir=seeded_settings.data_dir,
        llm_provider="mock",
        embedding_provider="mock",
        chroma_collection_name="test_kb",
        rag_min_relevance_score=0.95,
    )
    monkeypatch.setattr("app.api.routes.knowledge.settings", strict_settings)
    low_rel_res = client.post("/api/knowledge/ask", json={"question": "Quantum blockchain billing?"})
    assert low_rel_res.status_code == 200
    assert low_rel_res.json()["insufficient_evidence"] is True
    assert low_rel_res.json()["citations"] == []

    # 3. LLM itself declines due to insufficient evidence
    permissive_settings = Settings(
        data_dir=seeded_settings.data_dir,
        llm_provider="mock",
        embedding_provider="mock",
        chroma_collection_name="test_kb",
        rag_min_relevance_score=0.0,
    )
    declining_llm = _StubGeminiProvider(
        reply="The knowledge base does not contain enough information about Kubernetes autoscaling."
    )
    monkeypatch.setattr("app.api.routes.knowledge.settings", permissive_settings)
    monkeypatch.setattr("app.api.routes.knowledge.get_llm_provider", lambda _s: declining_llm)
    declined_res = client.post("/api/knowledge/ask", json={"question": "How does Kubernetes autoscaling work?"})
    assert declined_res.status_code == 200
    assert declined_res.json()["grounded"] is False
    assert declined_res.json()["insufficient_evidence"] is True
    assert declined_res.json()["citations"] == []


def test_llm_provider_failure_and_invalid_requests(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    test_settings = _seed_knowledge_base(tmp_path)
    failing_llm = _StubGeminiProvider(error=LLMProviderError("Gemini generation failed (TimeoutError)"))
    monkeypatch.setattr("app.api.routes.knowledge.settings", test_settings)
    monkeypatch.setattr("app.api.routes.knowledge.get_llm_provider", lambda _s: failing_llm)

    client = TestClient(app)

    # Provider failure -> 502 without leaking secrets
    err_res = client.post("/api/knowledge/ask", json={"question": "Where is Additional CSS?"})
    assert err_res.status_code == 502
    assert "Gemini generation failed" in err_res.json()["detail"]

    # Invalid blank question -> 400; schema invalid -> 422
    blank_res = client.post("/api/knowledge/ask", json={"question": "   "})
    assert blank_res.status_code == 400
    bad_top_k = client.post("/api/knowledge/ask", json={"question": "CSS?", "top_k": 0})
    assert bad_top_k.status_code == 422
    empty_question = client.post("/api/knowledge/ask", json={"question": ""})
    assert empty_question.status_code == 422


def test_search_health_stats_and_feedback_persistence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    test_settings = _seed_knowledge_base(tmp_path)
    monkeypatch.setattr("app.api.routes.knowledge.settings", test_settings)

    client = TestClient(app)

    # Search API returns chunks without calling LLM
    search_res = client.post(
        "/api/knowledge/search",
        json={"query": "Domain Manager Mailboxes MX records", "top_k": 2},
    )
    assert search_res.status_code == 200
    search_data = search_res.json()
    assert search_data["total_results"] == 2
    assert search_data["results"][0]["title"] == "Emails » Email Accounts"

    # Health API
    health_res = client.get("/api/knowledge/health")
    assert health_res.status_code == 200
    health_data = health_res.json()
    assert health_data["status"] == "ok"
    assert health_data["vector_store"]["chunk_count"] == 2

    # Stats API before feedback
    stats_res = client.get("/api/knowledge/stats")
    assert stats_res.status_code == 200
    stats_data = stats_res.json()
    assert stats_data["scraped_articles_count"] == 2
    assert stats_data["chunked_articles_count"] == 2
    assert stats_data["indexed_articles_count"] == 2
    assert stats_data["indexed_chunks_count"] == 2
    assert stats_data["feedback_count"] == 0

    # Submit feedback and verify persistence + untrusted-by-default safeguard
    fb_res = client.post(
        "/api/knowledge/feedback",
        json={
            "question": "Where are mailboxes managed?",
            "generated_answer": "In Settings > Domain Manager > Mailboxes.",
            "expert_correction": "Confirmed: Settings > Domain Manager > Mailboxes (also via Emails > Email Accounts).",
            "approved_by_expert": True,
            "citations": [
                {
                    "chunk_id": search_data["results"][0]["chunk_id"],
                    "article_id": search_data["results"][0]["article_id"],
                    "title": search_data["results"][0]["title"],
                    "source_url": search_data["results"][0]["source_url"],
                    "supporting_excerpt": search_data["results"][0]["text"][:100],
                    "relevance_score": search_data["results"][0]["score"],
                }
            ],
        },
    )
    assert fb_res.status_code == 201
    fb_body = fb_res.json()
    assert fb_body["status"] == "expert_approved"
    assert fb_body["trusted_for_retrieval"] is False

    # Persisted on disk & reflected in GET /feedback and /stats without altering vector store
    assert test_settings.feedback_file.exists()
    stored = FeedbackStore(test_settings.feedback_file).list_all()
    assert len(stored) == 1
    assert stored[0].feedback_id == fb_body["feedback_id"]
    assert client.get("/api/knowledge/stats").json()["feedback_count"] == 1
    assert client.get("/api/knowledge/stats").json()["indexed_chunks_count"] == 2


def test_replaceable_llm_providers_and_secret_safety() -> None:
    default_gemini = get_llm_provider(Settings(llm_provider="gemini", gemini_api_key="super-secret-key-123"))
    assert isinstance(default_gemini, GeminiLLMProvider)
    assert default_gemini.provider_name == "gemini"
    assert default_gemini.model_name == "gemini-3.5-flash-lite"
    assert "super-secret-key-123" not in repr(default_gemini)

    custom_gemini = get_llm_provider(
        Settings(llm_provider="gemini", gemini_api_key="x", gemini_model="gemini-custom-test")
    )
    assert custom_gemini.model_name == "gemini-custom-test"

    claude = get_llm_provider(Settings(llm_provider="claude", anthropic_api_key=""))
    assert isinstance(claude, ClaudeLLMProvider)
    assert claude.provider_name == "claude"

    mock = get_llm_provider(Settings(llm_provider="mock"))
    assert isinstance(mock, MockLLMProvider)
    assert mock.provider_name == "mock"


def test_insufficient_evidence_reports_configured_gemini_model(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    empty_settings = Settings(
        data_dir=tmp_path / "empty_data",
        llm_provider="gemini",
        gemini_model="gemini-3.5-flash-lite",
        embedding_provider="mock",
        chroma_collection_name="empty_kb_model_check",
    )
    monkeypatch.setattr("app.api.routes.knowledge.settings", empty_settings)

    client = TestClient(app)
    res = client.post("/api/knowledge/ask", json={"question": "Unrelated topic?"})
    assert res.status_code == 200
    body = res.json()
    assert body["insufficient_evidence"] is True
    assert body["provider"] == "gemini"
    assert body["model"] == "gemini-3.5-flash-lite"
