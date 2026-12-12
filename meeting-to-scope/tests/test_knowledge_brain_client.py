import asyncio

import httpx
import pytest

from app.clients.knowledge_brain_client import (
    KnowledgeBrainClient,
    KnowledgeBrainError,
    KnowledgeBrainTimeoutError,
)


def test_knowledge_brain_client_health_search_ask() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/knowledge/health":
            return httpx.Response(
                200,
                json={
                    "status": "ok",
                    "service": "knowledge-brain",
                    "llm_provider": "gemini",
                    "embedding_provider": "sentence-transformers",
                    "vector_store": {
                        "status": "ok",
                        "collection": "knowledge_chunks",
                        "chunk_count": 9729,
                        "detail": None,
                    },
                },
            )
        if request.url.path == "/api/knowledge/search":
            return httpx.Response(
                200,
                json={
                    "query": "301 redirects",
                    "top_k": 3,
                    "total_results": 1,
                    "results": [
                        {
                            "chunk_id": "f70de92e416580b8:chunk:0002",
                            "article_id": "f70de92e416580b8",
                            "title": "301 Redirects",
                            "source_url": "https://support.brilliantdirectories.com/support/solutions/articles/5000682632-301-redirects",
                            "chunk_index": 2,
                            "text": "Go to Developer Hub > 301 Redirect Rules.",
                            "score": 0.72,
                            "headings": ["301 Redirects"],
                            "images": [],
                            "metadata": {},
                        }
                    ],
                },
            )
        if request.url.path == "/api/knowledge/ask":
            return httpx.Response(
                200,
                json={
                    "question": "Can we import categories via CSV?",
                    "answer": "Yes, up to 3 levels via CSV [1].",
                    "grounded": True,
                    "insufficient_evidence": False,
                    "provider": "gemini",
                    "model": "gemini-3.5-flash-lite",
                    "citations": [
                        {
                            "chunk_id": "3fb67f5ed881d734:chunk:0000",
                            "article_id": "3fb67f5ed881d734",
                            "title": "How To Import Categories Via CSV File",
                            "source_url": "https://support.brilliantdirectories.com/support/solutions/articles/5000558401-how-to-import-categories-via-csv-file",
                            "supporting_excerpt": "Import up to 3 levels of categories...",
                            "relevance_score": 0.76,
                        }
                    ],
                },
            )
        return httpx.Response(404, json={"detail": "Not found"})

    client = KnowledgeBrainClient(
        "http://127.0.0.1:8001",
        transport=httpx.MockTransport(handler),
    )

    health = asyncio.run(client.health())
    assert health.status == "ok"
    assert health.vector_store.chunk_count == 9729

    search_res = asyncio.run(client.search("301 redirects", top_k=3))
    assert search_res.total_results == 1
    assert search_res.results[0].title == "301 Redirects"

    ask_res = asyncio.run(client.ask("Can we import categories via CSV?", top_k=3))
    assert ask_res.grounded is True
    assert ask_res.citations[0].article_id == "3fb67f5ed881d734"


def test_knowledge_brain_client_errors_and_timeout() -> None:
    def error_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/knowledge/ask":
            raise httpx.ReadTimeout("simulated timeout")
        return httpx.Response(502, json={"detail": "Gemini generation failed"})

    client = KnowledgeBrainClient(
        "http://127.0.0.1:8001",
        timeout_seconds=1.0,
        transport=httpx.MockTransport(error_handler),
    )

    with pytest.raises(KnowledgeBrainError) as exc_info:
        asyncio.run(client.search("301 redirects"))
    assert exc_info.value.status_code == 502
    assert exc_info.value.detail == "Gemini generation failed"

    with pytest.raises(KnowledgeBrainTimeoutError):
        asyncio.run(client.ask("How do 301 redirects work?"))

    with pytest.raises(KnowledgeBrainError):
        asyncio.run(client.search("   "))
