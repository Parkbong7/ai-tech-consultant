import asyncio
from datetime import datetime, timezone
import json
from typing import Any, Callable

from fastapi.testclient import TestClient
import httpx
import pytest
from pydantic import ValidationError

from app.agents.product_researcher import ProductResearcherAgent
from app.agents.proposal_writer import ProposalWriterAgent
from app.agents.requirement_analyst import RequirementAnalystAgent
from app.agents.scope_estimator import ScopeEstimatorAgent
from app.api import routes
from app.clients.knowledge_brain_client import (
    KnowledgeBrainClient,
    KnowledgeBrainError,
    KnowledgeBrainTimeoutError,
)
from app.main import app
from app.models.scope import (
    DeveloperEstimate,
    ExtractedRequirement,
    KnowledgeCitation,
    MeetingTranscriptInput,
    ProductResearchFinding,
    RequirementAnalysisResult,
    ScopeEstimationResult,
    ScopeItem,
)
from app.orchestrator import ScopeOrchestrator
from app.providers.base import LLMProviderError


class _StubLLM:
    def __init__(self, handler: Callable[[str, str | None], Any]) -> None:
        self.provider_name = "stub"
        self.model_name = "stub-model"
        self._handler = handler
        self.calls: list[str] = []

    async def generate(self, prompt: str, *, system_prompt: str | None = None) -> str:
        return json.dumps(self._handler(prompt, system_prompt))

    async def generate_json(
        self,
        prompt: str,
        *,
        system_prompt: str | None = None,
        response_json_schema: dict[str, Any] | None = None,
        temperature: float = 0.1,
    ) -> Any:
        self.calls.append(system_prompt or "")
        return self._handler(prompt, system_prompt)


def _sample_transcript() -> MeetingTranscriptInput:
    return MeetingTranscriptInput(
        meeting_id="mtg-test-101",
        client_name="Northstar Directory",
        meeting_title="Discovery Workshop",
        participants=["Consultant", "Client Owner"],
        transcript_text=(
            "Client Owner: We need 301 SEO redirects for our migrated URLs, custom member tier "
            "pricing via ERP webhook sync, and a proprietary VR directory hologram map."
        ),
    )


def _kb_mock_client(handler: Callable[[httpx.Request], httpx.Response]) -> KnowledgeBrainClient:
    return KnowledgeBrainClient(
        base_url="http://127.0.0.1:8001",
        timeout_seconds=5.0,
        transport=httpx.MockTransport(handler),
    )


def _kb_search_response(query: str, results: list[dict[str, Any]], top_k: int = 4) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "query": query,
            "top_k": top_k,
            "total_results": len(results),
            "results": results,
        },
    )


def _kb_ask_response(
    question: str,
    *,
    answer: str,
    grounded: bool,
    insufficient_evidence: bool,
    citations: list[dict[str, Any]],
) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "question": question,
            "answer": answer,
            "grounded": grounded,
            "insufficient_evidence": insufficient_evidence,
            "provider": "gemini",
            "model": "gemini-3.5-flash-lite",
            "citations": citations,
        },
    )


def test_product_researcher_supported_unsupported_and_unknown_with_real_citations() -> None:
    reqs = [
        ExtractedRequirement(
            requirement_id="REQ-001",
            title="Configure 301 redirects",
            description="Preserve SEO URLs with 301 redirects",
            priority="must_have",
            category="seo",
        ),
        ExtractedRequirement(
            requirement_id="REQ-002",
            title="Two-way ERP billing sync",
            description="Sync membership invoices directly to legacy ERP",
            priority="should_have",
            category="integrations",
        ),
        ExtractedRequirement(
            requirement_id="REQ-003",
            title="VR hologram map",
            description="Render spatial hologram directory view",
            priority="nice_to_have",
            category="experimental",
        ),
    ]

    def kb_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        q = (body.get("query") or body.get("question") or "").lower()

        if "301 redirects" in q:
            if request.url.path.endswith("/search"):
                return _kb_search_response(
                    q,
                    [
                        {
                            "chunk_id": "chk-301-1",
                            "article_id": "art-301",
                            "title": "How to Set Up 301 Redirects",
                            "source_url": "https://support.brilliantdirectories.com/support/solutions/articles/1200000301",
                            "chunk_index": 0,
                            "text": "Use the built-in 301 Redirect Manager in Settings to map old URLs.",
                            "score": 0.91,
                        }
                    ],
                )
            return _kb_ask_response(
                q,
                answer="Brilliant Directories supports built-in 301 redirects via the Redirect Manager.",
                grounded=True,
                insufficient_evidence=False,
                citations=[
                    {
                        "chunk_id": "chk-301-1",
                        "article_id": "art-301",
                        "title": "How to Set Up 301 Redirects",
                        "source_url": "https://support.brilliantdirectories.com/support/solutions/articles/1200000301",
                        "supporting_excerpt": "Use the built-in 301 Redirect Manager in Settings.",
                        "relevance_score": 0.91,
                    }
                ],
            )

        if "erp billing" in q:
            if request.url.path.endswith("/search"):
                return _kb_search_response(
                    q,
                    [
                        {
                            "chunk_id": "chk-erp-1",
                            "article_id": "art-erp",
                            "title": "Supported Payment Gateways & Webhooks",
                            "source_url": "https://support.brilliantdirectories.com/support/solutions/articles/1200000402",
                            "chunk_index": 0,
                            "text": "Brilliant Directories does not include native ERP billing connectors; webhooks only send events.",
                            "score": 0.78,
                        }
                    ],
                )
            return _kb_ask_response(
                q,
                answer="Native ERP two-way billing sync is not supported natively.",
                grounded=True,
                insufficient_evidence=False,
                citations=[
                    {
                        "chunk_id": "chk-erp-1",
                        "article_id": "art-erp",
                        "title": "Supported Payment Gateways & Webhooks",
                        "source_url": "https://support.brilliantdirectories.com/support/solutions/articles/1200000402",
                        "supporting_excerpt": "Native ERP billing connectors are not built in.",
                        "relevance_score": 0.78,
                    }
                ],
            )

        # REQ-003 has no relevant Knowledge Brain docs -> low score & insufficient_evidence=True
        if request.url.path.endswith("/search"):
            return _kb_search_response(q, [])
        return _kb_ask_response(
            q,
            answer="Insufficient evidence in Knowledge Brain.",
            grounded=False,
            insufficient_evidence=True,
            citations=[],
        )

    llm_calls_for_prompts: list[str] = []

    def llm_handler(prompt: str, _sys: str | None) -> Any:
        llm_calls_for_prompts.append(prompt)
        if "REQ-001" in prompt:
            return {
                "supported_status": "supported",
                "evidence": "Built-in 301 Redirect Manager handles URL redirects.",
                "limitations": [],
            }
        return {
            "supported_status": "unsupported",
            "evidence": "Native two-way ERP sync is not supported; only outbound webhooks exist.",
            "limitations": ["Requires custom middleware outside Brilliant Directories."],
        }

    agent = ProductResearcherAgent(
        knowledge_client=_kb_mock_client(kb_handler),
        llm_provider=_StubLLM(llm_handler),
        min_relevance_score=0.25,
    )
    findings = asyncio.run(agent.research(reqs))

    assert len(findings) == 3
    # REQ-001 supported with verified KB citation
    assert findings[0].supported_status == "supported"
    assert findings[0].article_titles == ["How to Set Up 301 Redirects"]
    assert findings[0].citations[0].source_url == "https://support.brilliantdirectories.com/support/solutions/articles/1200000301"

    # REQ-002 unsupported with verified KB citation
    assert findings[1].supported_status == "unsupported"
    assert findings[1].article_titles == ["Supported Payment Gateways & Webhooks"]

    # REQ-003 had no citations -> strictly forced to unknown without asking LLM to guess
    assert findings[2].supported_status == "unknown"
    assert findings[2].citations == []
    assert len(llm_calls_for_prompts) == 2

    # Malformed LLM output on ProductResearcherAgent falls back to unknown while preserving real KB citations
    bad_llm_researcher = ProductResearcherAgent(
        knowledge_client=_kb_mock_client(kb_handler),
        llm_provider=_StubLLM(lambda _p, _s: {"supported_status": "definitely_maybe", "evidence": "", "limitations": []}),
    )
    fallback_finding = asyncio.run(bad_llm_researcher.research_requirement(reqs[0]))
    assert fallback_finding.validation_fallback is True
    assert fallback_finding.supported_status == "unknown"
    assert len(fallback_finding.citations) == 1


def test_developer_estimate_validation_and_scope_estimator_agent() -> None:
    # Direct Pydantic validation rejects inverted range
    with pytest.raises(ValidationError):
        DeveloperEstimate(
            scope_id="SCOPE-001",
            min_hours=12.0,
            max_hours=6.0,
            complexity="medium",
            confidence="medium",
            explanation="Invalid inverted range.",
        )

    analysis = RequirementAnalysisResult(
        meeting_id="mtg-1",
        client_name="Acme",
        meeting_title="Sync",
        original_transcript="Need redirects and custom ERP webhook.",
        summary="Two requirements.",
        requirements=[
            ExtractedRequirement(
                requirement_id="REQ-001",
                title="301 Redirects",
                description="Import SEO URLs",
                priority="must_have",
            ),
            ExtractedRequirement(
                requirement_id="REQ-002",
                title="ERP Sync",
                description="Custom billing integration",
                priority="should_have",
            ),
        ],
        provider="stub",
        model="stub",
        analyzed_at=datetime.now(timezone.utc),
    )
    findings = [
        ProductResearchFinding(
            requirement_id="REQ-001",
            requirement_title="301 Redirects",
            supported_status="supported",
            evidence="Built-in tool.",
        ),
        ProductResearchFinding(
            requirement_id="REQ-002",
            requirement_title="ERP Sync",
            supported_status="unsupported",
            evidence="Requires custom development.",
        ),
    ]

    estimator = ScopeEstimatorAgent(
        _StubLLM(
            lambda _p, _s: {
                "scope_items": [
                    {
                        "scope_id": "SCOPE-001",
                        "requirement_id": "REQ-001",
                        "title": "Configure 301 Redirects",
                        "work_type": "configuration",
                        "description": "Import redirects in built-in Redirect Manager.",
                        "dependencies": ["Legacy URL list"],
                        "assumptions": ["CSV provided by client"],
                        "exclusions": ["SEO copywriting"],
                    },
                    {
                        "scope_id": "SCOPE-002",
                        "requirement_id": "REQ-002",
                        "title": "Build ERP Webhook Bridge",
                        "work_type": "custom_development",
                        "description": "Develop middleware bridging BD webhooks to ERP API.",
                        "dependencies": ["ERP API credentials"],
                        "assumptions": ["ERP exposes REST endpoints"],
                        "exclusions": ["Legacy ERP database refactoring"],
                    },
                ],
                "estimates": [
                    {
                        "scope_id": "SCOPE-001",
                        "min_hours": 2,
                        "max_hours": 4,
                        "complexity": "low",
                        "confidence": "high",
                        "explanation": "Standard settings configuration and import QA.",
                        "uncertainties": [],
                    },
                    {
                        "scope_id": "SCOPE-002",
                        "min_hours": 16,
                        "max_hours": 28,
                        "complexity": "high",
                        "confidence": "low",
                        "explanation": "Depends on external ERP authentication and retry semantics.",
                        "uncertainties": ["ERP rate limits and schema version unverified"],
                    },
                ],
                "assumptions": ["Client provides sandbox access."],
                "exclusions": ["Third-party ERP licensing fees."],
            }
        )
    )
    res = asyncio.run(estimator.estimate(analysis, findings))

    assert res.validation_fallback is False
    assert res.configuration_min_hours == 2.0
    assert res.configuration_max_hours == 4.0
    assert res.custom_development_min_hours == 16.0
    assert res.custom_development_max_hours == 28.0
    assert res.total_min_hours == 18.0
    assert res.total_max_hours == 32.0

    # Malformed estimate (max < min) triggers safe fallback
    bad_estimator = ScopeEstimatorAgent(
        _StubLLM(
            lambda _p, _s: {
                "scope_items": [
                    {
                        "scope_id": "SCOPE-001",
                        "requirement_id": "REQ-001",
                        "title": "X",
                        "work_type": "configuration",
                        "description": "Y",
                        "dependencies": [],
                        "assumptions": [],
                        "exclusions": [],
                    }
                ],
                "estimates": [
                    {
                        "scope_id": "SCOPE-001",
                        "min_hours": 20,
                        "max_hours": 5,
                        "complexity": "low",
                        "confidence": "low",
                        "explanation": "Bad inverted hours",
                        "uncertainties": [],
                    }
                ],
                "assumptions": [],
                "exclusions": [],
            }
        )
    )
    bad_res = asyncio.run(bad_estimator.estimate(analysis, findings))
    assert bad_res.validation_fallback is True
    assert bad_res.total_min_hours == 0.0
    assert bad_res.total_max_hours == 0.0


def test_proposal_writer_citations_and_mandatory_human_approval() -> None:
    analysis = RequirementAnalysisResult(
        meeting_id="mtg-2",
        client_name="Beta Corp",
        meeting_title="Kickoff",
        original_transcript="Transcript.",
        summary="Summary",
        requirements=[
            ExtractedRequirement(
                requirement_id="REQ-001",
                title="301 Redirects",
                description="Redirect legacy URLs",
                priority="must_have",
            )
        ],
        open_questions=["How many URLs need redirecting?"],
        provider="stub",
        model="stub",
        analyzed_at=datetime.now(timezone.utc),
    )
    citation = KnowledgeCitation(
        chunk_id="c1",
        article_id="a1",
        title="301 Redirect Manager",
        source_url="https://support.brilliantdirectories.com/support/solutions/articles/1200000301",
        supporting_excerpt="Manage 301 redirects natively.",
        relevance_score=0.92,
    )
    findings = [
        ProductResearchFinding(
            requirement_id="REQ-001",
            requirement_title="301 Redirects",
            supported_status="supported",
            evidence="Built-in support.",
            article_titles=["301 Redirect Manager"],
            citations=[citation],
        )
    ]
    estimation = ScopeEstimationResult(
        scope_items=[
            ScopeItem(
                scope_id="SCOPE-001",
                requirement_id="REQ-001",
                title="Redirect configuration",
                work_type="configuration",
                description="Upload and test redirects.",
            )
        ],
        estimates=[
            DeveloperEstimate(
                scope_id="SCOPE-001",
                min_hours=3,
                max_hours=5,
                complexity="low",
                confidence="high",
                explanation="Built-in import.",
            )
        ],
        total_min_hours=3.0,
        total_max_hours=5.0,
        configuration_min_hours=3.0,
        configuration_max_hours=5.0,
    )

    # Even if LLM output tries to set approval flags or invent citations, Python layer enforces ground truth.
    writer = ProposalWriterAgent(
        _StubLLM(
            lambda _p, _s: {
                "project_overview": "Configure redirects cleanly without traffic loss.",
                "client_requirements": ["Configure 301 redirects for legacy URLs."],
                "existing_product_capabilities": ["Brilliant Directories includes a 301 Redirect Manager."],
                "proposed_solution": "Import and validate the legacy URL mapping.",
                "scope_of_work": ["Configure built-in 301 Redirect Manager rules."],
                "deliverables": ["Verified 301 redirect map in production."],
                "estimated_development_effort": "3 to 5 hours of configuration.",
                "assumptions": ["Client provides spreadsheet."],
                "exclusions": ["Paid SEO audit."],
                "open_questions": [],
                "approval_status": "approved",
                "requires_human_approval": False,
                "auto_send_enabled": True,
            }
        )
    )
    proposal = asyncio.run(writer.write(analysis, findings, estimation))

    assert proposal.approval_status == "pending_human_approval"
    assert proposal.requires_human_approval is True
    assert proposal.auto_send_enabled is False
    assert proposal.total_min_hours == 3.0
    assert proposal.total_max_hours == 5.0
    assert proposal.citations == [citation]
    assert "How many URLs need redirecting?" in proposal.open_questions

    # Malformed output / LLM error still returns structured fallback with human approval enforced
    failing_writer = ProposalWriterAgent(
        _StubLLM(lambda _p, _s: (_ for _ in ()).throw(LLMProviderError("Malformed JSON from model")))
    )
    fallback_proposal = asyncio.run(failing_writer.write(analysis, findings, estimation))
    assert fallback_proposal.validation_fallback is True
    assert fallback_proposal.approval_status == "pending_human_approval"
    assert fallback_proposal.requires_human_approval is True
    assert fallback_proposal.auto_send_enabled is False
    assert fallback_proposal.citations == [citation]


def test_full_orchestration_and_api_endpoint_and_kb_failures(tmp_path: Any) -> None:
    stage_order: list[str] = []

    def llm_router(prompt: str, system_prompt: str | None) -> Any:
        sp = system_prompt or ""
        if "Requirement Analyst" in sp:
            stage_order.append("requirement_analyst")
            return {
                "summary": "Client needs 301 redirects configured.",
                "requirements": [
                    {
                        "requirement_id": "REQ-001",
                        "title": "301 Redirects",
                        "description": "Preserve legacy URLs",
                        "priority": "must_have",
                        "category": "seo",
                        "assumptions": ["CSV exists"],
                        "ambiguities": ["Exact URL count unknown"],
                    }
                ],
                "global_assumptions": ["Staging tested first"],
                "open_questions": ["How many legacy URLs?"],
            }
        if "Product Researcher" in sp:
            stage_order.append("product_researcher")
            return {
                "supported_status": "supported",
                "evidence": "Built-in 301 Redirect Manager.",
                "limitations": [],
            }
        if "Scope Estimator" in sp:
            stage_order.append("scope_estimator")
            return {
                "scope_items": [
                    {
                        "scope_id": "SCOPE-001",
                        "requirement_id": "REQ-001",
                        "title": "Configure 301 Redirects",
                        "work_type": "configuration",
                        "description": "Import URL redirect map.",
                        "dependencies": [],
                        "assumptions": [],
                        "exclusions": [],
                    }
                ],
                "estimates": [
                    {
                        "scope_id": "SCOPE-001",
                        "min_hours": 2,
                        "max_hours": 4,
                        "complexity": "low",
                        "confidence": "high",
                        "explanation": "Built-in import.",
                        "uncertainties": [],
                    }
                ],
                "assumptions": [],
                "exclusions": [],
            }
        stage_order.append("proposal_writer")
        return {
            "project_overview": "Configure built-in 301 redirects.",
            "client_requirements": ["Preserve SEO URLs via 301 redirects."],
            "existing_product_capabilities": ["Built-in 301 Redirect Manager."],
            "proposed_solution": "Use built-in Redirect Manager.",
            "scope_of_work": ["Import and verify URL redirects."],
            "deliverables": ["Tested redirect configuration."],
            "estimated_development_effort": "2 to 4 configuration hours.",
            "assumptions": ["Staging domain ready."],
            "exclusions": ["New content creation."],
            "open_questions": ["Confirm legacy URL count."],
        }

    def kb_success(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/search"):
            return _kb_search_response(
                "redirects",
                [
                    {
                        "chunk_id": "chk-1",
                        "article_id": "art-1",
                        "title": "301 Redirect Manager",
                        "source_url": "https://support.brilliantdirectories.com/support/solutions/articles/1200000301",
                        "chunk_index": 0,
                        "text": "Manage 301 redirects natively.",
                        "score": 0.89,
                    }
                ],
            )
        return _kb_ask_response(
            "redirects",
            answer="Supported via Redirect Manager.",
            grounded=True,
            insufficient_evidence=False,
            citations=[],
        )

    orchestrator = ScopeOrchestrator.from_dependencies(
        knowledge_client=_kb_mock_client(kb_success),
        llm_provider=_StubLLM(llm_router),
    )

    payload = _sample_transcript()
    res = asyncio.run(orchestrator.generate_proposal(payload))

    assert stage_order == [
        "requirement_analyst",
        "product_researcher",
        "scope_estimator",
        "proposal_writer",
    ]
    assert res.original_transcript == payload.transcript_text
    assert res.proposal.approval_status == "pending_human_approval"
    assert res.proposal.requires_human_approval is True
    assert res.proposal.auto_send_enabled is False
    assert len(res.proposal.citations) == 1

    # API route integration test with dependency override
    from app.storage.proposal_store import ProposalStore

    original_factory = routes.get_scope_orchestrator
    original_store_factory = routes.get_proposal_store
    try:
        routes.get_proposal_store = lambda: ProposalStore(tmp_path / "proposals")  # type: ignore[assignment]
        routes.get_scope_orchestrator = lambda: orchestrator  # type: ignore[assignment]
        client = TestClient(app)
        api_res = client.post(
            "/api/scope/generate-proposal",
            json=payload.model_dump(),
        )
        assert api_res.status_code == 200
        body = api_res.json()
        assert body["meeting_id"] == "mtg-test-101"
        assert body["original_transcript"] == payload.transcript_text
        assert body["proposal"]["approval_status"] == "pending_human_approval"
        assert body["proposal"]["requires_human_approval"] is True
        assert body["proposal"]["auto_send_enabled"] is False

        # Knowledge Brain HTTP 503 failure -> maps cleanly to 503
        def kb_down(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(503, json={"detail": "Vector store offline"})

        routes.get_scope_orchestrator = lambda: ScopeOrchestrator.from_dependencies(  # type: ignore[assignment]
            knowledge_client=_kb_mock_client(kb_down),
            llm_provider=_StubLLM(llm_router),
        )
        fail_res = client.post("/api/scope/generate-proposal", json=payload.model_dump())
        assert fail_res.status_code in {502, 503}

        # Knowledge Brain timeout -> maps cleanly to 504
        class _TimeoutKB(KnowledgeBrainClient):
            async def search(self, query: str, *, top_k: int = 5) -> Any:
                raise KnowledgeBrainTimeoutError("KB timed out")

        routes.get_scope_orchestrator = lambda: ScopeOrchestrator.from_dependencies(  # type: ignore[assignment]
            knowledge_client=_TimeoutKB(base_url="http://127.0.0.1:8001"),
            llm_provider=_StubLLM(llm_router),
        )
        timeout_res = client.post("/api/scope/generate-proposal", json=payload.model_dump())
        assert timeout_res.status_code == 504
    finally:
        routes.get_scope_orchestrator = original_factory
        routes.get_proposal_store = original_store_factory
