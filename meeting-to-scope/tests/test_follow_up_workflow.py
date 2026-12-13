import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Callable

from fastapi.testclient import TestClient
import httpx
import pytest
from pydantic import ValidationError

from app.api import routes
from app.clients.knowledge_brain_client import KnowledgeBrainClient
from app.main import app
from app.models.scope import (
    ClientProposal,
    DeveloperEstimate,
    ExtractedRequirement,
    FollowUpMeetingInput,
    GenerateProposalResponse,
    KnowledgeCitation,
    ProductResearchFinding,
    RequirementAnalysisResult,
    ScopeChangeItem,
    ScopeItem,
)
from app.orchestrator import FollowUpOrchestrator, ScopeOrchestrator
from app.providers.base import LLMProviderError
from app.storage.proposal_store import ProposalStore


class _StubLLM:
    def __init__(self, handler: Callable[[str, str | None], Any]) -> None:
        self.provider_name = "stub"
        self.model_name = "stub-model"
        self._handler = handler
        self.prompts: list[str] = []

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
        self.prompts.append(system_prompt or "")
        return self._handler(prompt, system_prompt)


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


def _seed_original_proposal(tmp_path: Path) -> tuple[ProposalStore, GenerateProposalResponse]:
    store = ProposalStore(tmp_path / "proposals")
    citation = KnowledgeCitation(
        chunk_id="chk-301",
        article_id="art-301",
        title="301 Redirect Manager",
        source_url="https://support.brilliantdirectories.com/support/solutions/articles/1200000301",
        supporting_excerpt="Manage 301 permanent redirects cleanly.",
        relevance_score=0.91,
    )
    record = GenerateProposalResponse(
        meeting_id="mtg-orig-001",
        original_transcript=(
            "We need 301 redirects configured, CSV business member import, and custom branding CSS."
        ),
        extracted_requirements=RequirementAnalysisResult(
            meeting_id="mtg-orig-001",
            client_name="Northstar Directory",
            meeting_title="Initial Discovery",
            original_transcript="We need 301 redirects configured, CSV business member import, and custom branding CSS.",
            summary="Three initial requirements.",
            requirements=[
                ExtractedRequirement(
                    requirement_id="REQ-001",
                    title="Configure 301 redirects",
                    description="Map 300 legacy URLs with 301 redirects.",
                    priority="must_have",
                    category="seo",
                ),
                ExtractedRequirement(
                    requirement_id="REQ-002",
                    title="CSV member import",
                    description="Import 5,000 existing business listings via CSV.",
                    priority="must_have",
                    category="data_migration",
                ),
                ExtractedRequirement(
                    requirement_id="REQ-003",
                    title="Custom branding CSS",
                    description="Style header and footer branding.",
                    priority="should_have",
                    category="design",
                ),
            ],
            global_assumptions=["Staging tested first."],
            open_questions=["Share legacy URL list."],
            provider="stub",
            model="stub-model",
            analyzed_at=datetime.now(timezone.utc),
        ),
        product_research=[
            ProductResearchFinding(
                requirement_id="REQ-001",
                requirement_title="Configure 301 redirects",
                supported_status="supported",
                evidence="Built-in Redirect Manager.",
                article_titles=["301 Redirect Manager"],
                citations=[citation],
            )
        ],
        scope_items=[
            ScopeItem(
                scope_id="SCOPE-001",
                requirement_id="REQ-001",
                title="Configure 301 redirects",
                work_type="configuration",
                description="Upload and test 301 redirect map.",
            ),
            ScopeItem(
                scope_id="SCOPE-002",
                requirement_id="REQ-002",
                title="CSV member import",
                work_type="configuration",
                description="Import 5,000 member CSV.",
            ),
            ScopeItem(
                scope_id="SCOPE-003",
                requirement_id="REQ-003",
                title="Custom branding CSS",
                work_type="custom_development",
                description="Implement custom CSS theme overrides.",
            ),
        ],
        estimates=[
            DeveloperEstimate(
                scope_id="SCOPE-001",
                min_hours=2.0,
                max_hours=4.0,
                complexity="low",
                confidence="high",
                explanation="Standard 301 rules.",
            ),
            DeveloperEstimate(
                scope_id="SCOPE-002",
                min_hours=4.0,
                max_hours=6.0,
                complexity="medium",
                confidence="high",
                explanation="Standard CSV import.",
            ),
            DeveloperEstimate(
                scope_id="SCOPE-003",
                min_hours=8.0,
                max_hours=12.0,
                complexity="medium",
                confidence="medium",
                explanation="Custom CSS adjustments.",
            ),
        ],
        proposal=ClientProposal(
            proposal_id="PROP-ORIG-001",
            meeting_id="mtg-orig-001",
            client_name="Northstar Directory",
            project_overview="Launch Brilliant Directories with SEO redirects, CSV import, and branding.",
            client_requirements=[
                "Configure 301 redirects",
                "CSV member import",
                "Custom branding CSS",
            ],
            existing_product_capabilities=["Built-in 301 Redirect Manager."],
            proposed_solution="Configure native tools and apply custom CSS overrides.",
            scope_of_work=[
                "Configure 301 redirects",
                "CSV member import",
                "Custom branding CSS",
            ],
            deliverables=["Imported directory with verified redirects and styling."],
            estimated_development_effort="14.0 to 22.0 hours",
            total_min_hours=14.0,
            total_max_hours=22.0,
            assumptions=["Client provides clean CSV data."],
            exclusions=["Native mobile apps (iOS/Android) are excluded."],
            open_questions=["Share legacy URL list."],
            citations=[citation],
            generated_at=datetime.now(timezone.utc),
        ),
    )
    store.save(record)
    return store, record


def test_out_of_scope_model_requires_explicit_evidence() -> None:
    with pytest.raises(ValidationError):
        ScopeChangeItem(
            change_id="CHG-001",
            requirement_key="FREQ-001",
            original_requirement_id=None,
            title="Native iOS Mobile App",
            change_status="newly_added",
            coverage_status="out_of_scope",
            already_covered_by_original_scope=False,
            requires_additional_configuration=False,
            requires_additional_custom_development=False,
            out_of_scope=True,
            rationale="Client asked for a native mobile app.",
            out_of_scope_evidence="",
        )


def test_follow_up_no_scope_changes(tmp_path: Path) -> None:
    store, _orig = _seed_original_proposal(tmp_path)
    kb_calls = 0

    def kb_handler(_req: httpx.Request) -> httpx.Response:
        nonlocal kb_calls
        kb_calls += 1
        return _kb_search_response("none", [])

    def llm_handler(_prompt: str, system_prompt: str | None) -> Any:
        sp = system_prompt or ""
        if "comparing an approved initial project scope" in sp:
            return {
                "comparisons": [
                    {
                        "change_status": "unchanged",
                        "original_requirement_id": "REQ-001",
                        "title": "Configure 301 redirects",
                        "priority": "must_have",
                        "reason": "Reconfirmed with no changes.",
                    },
                    {
                        "change_status": "unchanged",
                        "original_requirement_id": "REQ-002",
                        "title": "CSV member import",
                        "priority": "must_have",
                        "reason": "Reconfirmed with no changes.",
                    },
                    {
                        "change_status": "unchanged",
                        "original_requirement_id": "REQ-003",
                        "title": "Custom branding CSS",
                        "priority": "should_have",
                        "reason": "Reconfirmed with no changes.",
                    },
                ]
            }
        return {
            "change_summary": "All initial scope items were reconfirmed with zero changes.",
            "proposed_solution": "Proceed with original approved scope.",
            "deliverables": ["Original deliverables unchanged."],
            "assumptions": [],
            "exclusions": [],
            "open_questions": [],
        }

    orchestrator = FollowUpOrchestrator.from_dependencies(
        proposal_store=store,
        knowledge_client=_kb_mock_client(kb_handler),
        llm_provider=_StubLLM(llm_handler),
    )

    result = asyncio.run(
        orchestrator.analyze_follow_up(
            FollowUpMeetingInput(
                original_meeting_id="mtg-orig-001",
                original_proposal_id="PROP-ORIG-001",
                follow_up_meeting_id="mtg-fu-001",
                follow_up_transcript="Everything looks good as proposed; please proceed as planned.",
            )
        )
    )

    assert kb_calls == 0
    assert result.scope_changes == []
    assert all(c.change_status == "unchanged" for c in result.requirement_comparisons)
    assert result.updated_estimates.original_total_min_hours == 14.0
    assert result.updated_estimates.original_total_max_hours == 22.0
    assert result.updated_estimates.revised_total_min_hours == 14.0
    assert result.updated_estimates.revised_total_max_hours == 22.0
    assert result.updated_estimates.delta_min_hours == 0.0
    assert result.updated_estimates.delta_max_hours == 0.0
    assert result.revised_proposal.approval_status == "pending_human_approval"
    assert result.revised_proposal.requires_human_approval is True
    assert result.revised_proposal.auto_send_enabled is False


def test_follow_up_added_modified_removed_out_of_scope_and_recalculation(tmp_path: Path) -> None:
    store, _orig = _seed_original_proposal(tmp_path)

    def kb_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        q = (body.get("query") or body.get("question") or "").lower()
        if "custom branding" in q or "dashboard" in q:
            if request.url.path.endswith("/search"):
                return _kb_search_response(
                    q,
                    [
                        {
                            "chunk_id": "chk-dash",
                            "article_id": "art-dash",
                            "title": "Member Dashboard Widgets",
                            "source_url": "https://support.brilliantdirectories.com/support/solutions/articles/1200000900",
                            "chunk_index": 0,
                            "text": "Custom dashboard tabs require custom widgets and CSS.",
                            "score": 0.84,
                        }
                    ],
                )
            return _kb_ask_response(
                q,
                answer="Custom member dashboard widgets can be built via custom widgets.",
                grounded=True,
                insufficient_evidence=False,
                citations=[],
            )
        if "webhook" in q or "slack" in q:
            if request.url.path.endswith("/search"):
                return _kb_search_response(
                    q,
                    [
                        {
                            "chunk_id": "chk-wh",
                            "article_id": "art-wh",
                            "title": "Configuring Outbound Webhooks",
                            "source_url": "https://support.brilliantdirectories.com/support/solutions/articles/1200000901",
                            "chunk_index": 0,
                            "text": "Webhooks can be configured per form trigger.",
                            "score": 0.88,
                        }
                    ],
                )
            return _kb_ask_response(
                q,
                answer="Outbound webhooks can be configured in Developer Hub.",
                grounded=True,
                insufficient_evidence=False,
                citations=[],
            )
        # Native mobile app -> no KB article -> unknown from KB, handled as out_of_scope via original exclusions
        if request.url.path.endswith("/search"):
            return _kb_search_response(q, [])
        return _kb_ask_response(
            q,
            answer="Insufficient evidence.",
            grounded=False,
            insufficient_evidence=True,
            citations=[],
        )

    def llm_handler(prompt: str, system_prompt: str | None) -> Any:
        sp = system_prompt or ""
        if "comparing an approved initial project scope" in sp:
            return {
                "comparisons": [
                    {
                        "change_status": "unchanged",
                        "original_requirement_id": "REQ-001",
                        "title": "Configure 301 redirects",
                        "priority": "must_have",
                        "reason": "Redirects remain unchanged.",
                    },
                    {
                        "change_status": "removed",
                        "original_requirement_id": "REQ-002",
                        "title": "CSV member import",
                        "priority": "must_have",
                        "reason": "Client team will run CSV import internally instead.",
                        "speaker_evidence": "Client: Drop the CSV import from scope; we'll upload it ourselves.",
                    },
                    {
                        "change_status": "modified",
                        "original_requirement_id": "REQ-003",
                        "title": "Custom branding CSS + member dashboard tabs",
                        "updated_description": "Apply custom CSS branding plus two custom member dashboard widget tabs.",
                        "priority": "should_have",
                        "reason": "Expanded CSS work to cover custom dashboard widgets.",
                    },
                    {
                        "change_status": "newly_added",
                        "follow_up_requirement_id": "FREQ-001",
                        "title": "Outbound Slack signup webhooks",
                        "updated_description": "Configure webhook notifications to Slack on new signup.",
                        "priority": "should_have",
                        "reason": "New webhook request raised during follow-up.",
                    },
                    {
                        "change_status": "newly_added",
                        "follow_up_requirement_id": "FREQ-002",
                        "title": "Native iOS Mobile App",
                        "updated_description": "Build a standalone native iOS app.",
                        "priority": "nice_to_have",
                        "reason": "Requested standalone iOS mobile app.",
                    },
                ]
            }
        if "Technical Product Researcher" in sp:
            if "Native iOS" in prompt:
                return {"supported_status": "unsupported", "evidence": "No native iOS app builder.", "limitations": ["Outside BD web platform."]}
            if "Slack" in prompt or "webhook" in prompt:
                return {"supported_status": "supported", "evidence": "Built-in outbound webhooks exist.", "limitations": []}
            return {"supported_status": "partially_supported", "evidence": "Requires custom widgets.", "limitations": ["Requires custom widget coding."]}
        if "scope change analysis" in sp:
            return {
                "scope_changes": [
                    {
                        "requirement_key": "REQ-002",
                        "coverage_status": "already_covered",
                        "rationale": "Removed at client request; original 4-6h removed from active totals.",
                    },
                    {
                        "requirement_key": "REQ-003",
                        "coverage_status": "additional_custom_development",
                        "rationale": "Adding custom member dashboard tabs requires extra custom widget development beyond original CSS.",
                    },
                    {
                        "requirement_key": "FREQ-001",
                        "coverage_status": "additional_configuration",
                        "rationale": "Built-in outbound webhook triggers require additional configuration.",
                    },
                    {
                        "requirement_key": "FREQ-002",
                        "coverage_status": "out_of_scope",
                        "rationale": "Standalone native mobile apps are explicitly excluded from this web platform scope.",
                        "out_of_scope_evidence": "Initial proposal exclusions explicitly state: 'Native mobile apps (iOS/Android) are excluded.'",
                    },
                ],
                "affected_estimates": [
                    {
                        "requirement_key": "REQ-003",
                        "min_hours": 14.0,
                        "max_hours": 20.0,
                        "complexity": "medium",
                        "confidence": "medium",
                        "explanation": "Expanded CSS + 2 custom dashboard widget tabs.",
                        "uncertainties": ["Final wireframe layout pending."],
                    },
                    {
                        "requirement_key": "FREQ-001",
                        "min_hours": 3.0,
                        "max_hours": 5.0,
                        "complexity": "low",
                        "confidence": "high",
                        "explanation": "Configure webhook event and test payload.",
                        "uncertainties": [],
                    },
                ],
            }
        return {
            "change_summary": "Removed CSV import (-4 to -6h), expanded branding to custom dashboard widgets (+6 to +8h), added Slack webhooks (+3 to +5h), and flagged native iOS app as out of scope.",
            "proposed_solution": "Deliver 301 redirects, expanded branding/dashboard widgets, and webhook configuration.",
            "deliverables": ["301 redirects", "Custom dashboard & CSS", "Configured Slack signup webhook"],
            "assumptions": ["Client manages CSV import internally."],
            "exclusions": ["Native iOS app remains excluded."],
            "open_questions": ["Confirm Slack webhook endpoint URL."],
            "approval_status": "approved",
            "requires_human_approval": False,
            "auto_send_enabled": True,
        }

    orchestrator = FollowUpOrchestrator.from_dependencies(
        proposal_store=store,
        knowledge_client=_kb_mock_client(kb_handler),
        llm_provider=_StubLLM(llm_handler),
    )

    res = asyncio.run(
        orchestrator.analyze_follow_up(
            FollowUpMeetingInput(
                original_meeting_id="mtg-orig-001",
                original_proposal_id="PROP-ORIG-001",
                follow_up_meeting_id="mtg-fu-002",
                follow_up_transcript="Drop CSV import, expand branding for dashboard tabs, add Slack signup webhook, and also can you build a native iOS mobile app?",
            )
        )
    )

    # Requirement comparisons preserve original requirement IDs
    comp_by_key = {c.requirement_key: c for c in res.requirement_comparisons}
    assert comp_by_key["REQ-001"].change_status == "unchanged"
    assert comp_by_key["REQ-002"].change_status == "removed"
    assert comp_by_key["REQ-002"].original_requirement_id == "REQ-002"
    assert comp_by_key["REQ-003"].change_status == "modified"
    assert comp_by_key["REQ-003"].original_requirement_id == "REQ-003"
    assert comp_by_key["FREQ-001"].change_status == "newly_added"
    assert comp_by_key["FREQ-002"].change_status == "newly_added"

    # Scope changes classify config vs custom dev vs out_of_scope with evidence
    chg_by_key = {s.requirement_key: s for s in res.scope_changes}
    assert chg_by_key["REQ-003"].requires_additional_custom_development is True
    assert chg_by_key["FREQ-001"].requires_additional_configuration is True
    assert chg_by_key["FREQ-002"].out_of_scope is True
    assert "excluded" in (chg_by_key["FREQ-002"].out_of_scope_evidence or "").lower()

    # Deterministic hour recalculation:
    # Original = (2..4) + (4..6) + (8..12) = 14.0 .. 22.0
    # Revised  = REQ-001 (2..4) + REQ-002 removed (0..0) + REQ-003 updated (14..20) + FREQ-001 added (3..5) + FREQ-002 out_of_scope (0..0)
    #          = 19.0 .. 29.0
    # Delta    = +5.0 .. +7.0
    est = res.updated_estimates
    assert est.original_total_min_hours == 14.0
    assert est.original_total_max_hours == 22.0
    assert est.revised_total_min_hours == 19.0
    assert est.revised_total_max_hours == 29.0
    assert est.delta_min_hours == 5.0
    assert est.delta_max_hours == 7.0
    assert est.revised_configuration_min_hours == 5.0  # REQ-001 (2) + FREQ-001 (3)
    assert est.revised_custom_development_min_hours == 14.0  # REQ-003 (14)

    # Proposal revision gates & sections
    rev = res.revised_proposal
    assert rev.original_scope == ["Configure 301 redirects", "CSV member import", "Custom branding CSS"]
    assert rev.removed_requirements == ["CSV member import"]
    assert rev.modified_requirements == ["Custom branding CSS + member dashboard tabs"]
    assert "Outbound Slack signup webhooks" in rev.added_requirements
    assert any("Native iOS Mobile App" in item for item in rev.out_of_scope_items)
    assert rev.approval_status == "pending_human_approval"
    assert rev.requires_human_approval is True
    assert rev.auto_send_enabled is False
    assert len(rev.citations) >= 2


def test_follow_up_malformed_llm_falls_back_safely_with_approval_gate(tmp_path: Path) -> None:
    store, _orig = _seed_original_proposal(tmp_path)
    orchestrator = FollowUpOrchestrator.from_dependencies(
        proposal_store=store,
        knowledge_client=_kb_mock_client(lambda _r: _kb_search_response("x", [])),
        llm_provider=_StubLLM(lambda _p, _s: (_ for _ in ()).throw(LLMProviderError("Malformed JSON response"))),
    )

    res = asyncio.run(
        orchestrator.analyze_follow_up(
            FollowUpMeetingInput(
                original_meeting_id="mtg-orig-001",
                original_proposal_id="PROP-ORIG-001",
                follow_up_meeting_id="mtg-fu-bad",
                follow_up_transcript="Please adjust our scope slightly.",
            )
        )
    )

    assert res.validation_fallback is True
    assert res.updated_estimates.original_total_min_hours == 14.0
    assert res.updated_estimates.revised_total_min_hours == 14.0
    assert res.revised_proposal.approval_status == "pending_human_approval"
    assert res.revised_proposal.requires_human_approval is True
    assert res.revised_proposal.auto_send_enabled is False


def test_follow_up_api_missing_proposal_mismatch_and_end_to_end(tmp_path: Path) -> None:
    store = ProposalStore(tmp_path / "api_proposals")

    def kb_handler(request: httpx.Request) -> httpx.Response:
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
                        "score": 0.90,
                    }
                ],
            )
        return _kb_ask_response(
            "redirects",
            answer="Supported natively.",
            grounded=True,
            insufficient_evidence=False,
            citations=[],
        )

    def llm_router(_prompt: str, system_prompt: str | None) -> Any:
        sp = system_prompt or ""
        if "Requirement Analyst" in sp:
            return {
                "summary": "Redirect setup.",
                "requirements": [
                    {
                        "requirement_id": "REQ-001",
                        "title": "Configure 301 redirects",
                        "description": "Set up 301 redirects.",
                        "priority": "must_have",
                        "category": "seo",
                        "assumptions": [],
                        "ambiguities": [],
                    }
                ],
                "global_assumptions": [],
                "open_questions": [],
            }
        if "Product Researcher" in sp:
            return {"supported_status": "supported", "evidence": "Built-in.", "limitations": []}
        if "Scope Estimator" in sp:
            return {
                "scope_items": [
                    {
                        "scope_id": "SCOPE-001",
                        "requirement_id": "REQ-001",
                        "title": "Configure 301 redirects",
                        "work_type": "configuration",
                        "description": "Import URLs.",
                        "dependencies": [],
                        "assumptions": [],
                        "exclusions": [],
                    }
                ],
                "estimates": [
                    {
                        "scope_id": "SCOPE-001",
                        "min_hours": 2.0,
                        "max_hours": 4.0,
                        "complexity": "low",
                        "confidence": "high",
                        "explanation": "Standard config.",
                        "uncertainties": [],
                    }
                ],
                "assumptions": [],
                "exclusions": [],
            }
        if "non-technical client" in sp and "proposal revision" not in sp:
            return {
                "project_overview": "301 redirects setup.",
                "client_requirements": ["Configure 301 redirects."],
                "existing_product_capabilities": ["301 Redirect Manager"],
                "proposed_solution": "Use built-in Redirect Manager.",
                "scope_of_work": ["Configure 301 redirects"],
                "deliverables": ["Tested 301 rules"],
                "estimated_development_effort": "2 to 4 hours",
                "assumptions": [],
                "exclusions": [],
                "open_questions": [],
            }
        if "comparing an approved initial project scope" in sp:
            return {
                "comparisons": [
                    {
                        "change_status": "modified",
                        "original_requirement_id": "REQ-001",
                        "title": "Configure 301 redirects (2,000 URLs)",
                        "updated_description": "Map 2,000 URLs instead of 300.",
                        "priority": "must_have",
                        "reason": "Client expanded URL volume from 300 to 2,000.",
                    }
                ]
            }
        if "scope change analysis" in sp:
            return {
                "scope_changes": [
                    {
                        "requirement_key": "REQ-001",
                        "coverage_status": "additional_configuration",
                        "rationale": "Larger batch import requires additional QA and redirect verification.",
                    }
                ],
                "affected_estimates": [
                    {
                        "requirement_key": "REQ-001",
                        "min_hours": 4.0,
                        "max_hours": 7.0,
                        "complexity": "medium",
                        "confidence": "high",
                        "explanation": "Additional batch QA for 2,000 URLs.",
                        "uncertainties": [],
                    }
                ],
            }
        return {
            "change_summary": "Expanded 301 redirect volume from 300 to 2,000 URLs (+2.0 to +3.0h).",
            "proposed_solution": "Use Redirect Manager with staged CSV validation.",
            "deliverables": ["Tested 2,000-URL redirect map"],
            "assumptions": [],
            "exclusions": [],
            "open_questions": [],
        }

    orig_scope_factory = routes.get_scope_orchestrator
    orig_fu_factory = routes.get_follow_up_orchestrator
    orig_store_factory = routes.get_proposal_store
    try:
        kb = _kb_mock_client(kb_handler)
        stub_llm = _StubLLM(llm_router)
        routes.get_proposal_store = lambda: store  # type: ignore[assignment]
        routes.get_scope_orchestrator = lambda: ScopeOrchestrator.from_dependencies(  # type: ignore[assignment]
            knowledge_client=kb,
            llm_provider=stub_llm,
        )
        routes.get_follow_up_orchestrator = lambda: FollowUpOrchestrator.from_dependencies(  # type: ignore[assignment]
            proposal_store=store,
            knowledge_client=kb,
            llm_provider=stub_llm,
        )

        client = TestClient(app)

        # 1. Missing original proposal -> 404
        missing_res = client.post(
            "/api/scope/analyze-follow-up",
            json={
                "original_meeting_id": "mtg-does-not-exist",
                "original_proposal_id": "PROP-MISSING",
                "follow_up_meeting_id": "mtg-fu-1",
                "follow_up_transcript": "Checking changes.",
            },
        )
        assert missing_res.status_code == 404

        # 2. Generate initial proposal (auto-saved to ProposalStore)
        gen_res = client.post(
            "/api/scope/generate-proposal",
            json={
                "meeting_id": "mtg-e2e-001",
                "client_name": "Acme Directory",
                "meeting_title": "Discovery",
                "transcript_text": "We need 301 redirects for 300 URLs.",
            },
        )
        assert gen_res.status_code == 200
        proposal_id = gen_res.json()["proposal"]["proposal_id"]

        # 3. Wrong original_meeting_id for stored proposal -> 409 Conflict
        mismatch_res = client.post(
            "/api/scope/analyze-follow-up",
            json={
                "original_meeting_id": "mtg-wrong-id",
                "original_proposal_id": proposal_id,
                "follow_up_meeting_id": "mtg-fu-1",
                "follow_up_transcript": "Checking changes.",
            },
        )
        assert mismatch_res.status_code == 409

        # 4. Valid follow-up analysis against saved proposal
        fu_res = client.post(
            "/api/scope/analyze-follow-up",
            json={
                "original_meeting_id": "mtg-e2e-001",
                "original_proposal_id": proposal_id,
                "follow_up_meeting_id": "mtg-fu-e2e-002",
                "follow_up_transcript": "Actually we have 2,000 URLs to redirect instead of 300.",
            },
        )
        assert fu_res.status_code == 200
        fu_body = fu_res.json()
        assert fu_body["original_proposal_id"] == proposal_id
        assert fu_body["updated_estimates"]["original_total_min_hours"] == 2.0
        assert fu_body["updated_estimates"]["revised_total_min_hours"] == 4.0
        assert fu_body["updated_estimates"]["delta_min_hours"] == 2.0
        assert fu_body["updated_estimates"]["delta_max_hours"] == 3.0
        assert fu_body["revised_proposal"]["approval_status"] == "pending_human_approval"
        assert fu_body["revised_proposal"]["requires_human_approval"] is True
        assert fu_body["revised_proposal"]["auto_send_enabled"] is False

        # Human reviewer can approve the persisted revised proposal while auto_send_enabled stays False
        rev_id = fu_body["revised_proposal"]["proposal_id"]
        dec_res = client.post(
            f"/api/scope/proposals/{rev_id}/decision",
            json={
                "decision": "approved",
                "reviewer": "Practice Lead",
                "reviewer_notes": "Approved revised scope for manual client handoff.",
            },
        )
        assert dec_res.status_code == 200
        assert dec_res.json()["approval_status"] == "approved"
        assert dec_res.json()["auto_send_enabled"] is False
        reloaded_fu = store.get_follow_up(rev_id)
        assert reloaded_fu is not None
        assert reloaded_fu.revised_proposal.approval_status == "approved"
        assert reloaded_fu.revised_proposal.auto_send_enabled is False
    finally:
        routes.get_scope_orchestrator = orig_scope_factory
        routes.get_follow_up_orchestrator = orig_fu_factory
        routes.get_proposal_store = orig_store_factory
