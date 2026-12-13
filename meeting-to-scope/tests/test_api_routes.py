import httpx
from fastapi.testclient import TestClient
import pytest

from app.agents.requirement_analyst import RequirementAnalystAgent
from app.clients.knowledge_brain_client import KnowledgeBrainClient
from app.main import app
from app.providers.base import LLMConfigurationError
from app.providers.mock_provider import MockLLMProvider


def test_health_endpoint_with_reachable_and_unreachable_kb(monkeypatch: pytest.MonkeyPatch) -> None:
    client = TestClient(app)

    ok_transport = httpx.MockTransport(
        lambda _req: httpx.Response(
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
    )
    monkeypatch.setattr(
        "app.api.routes.get_knowledge_client",
        lambda: KnowledgeBrainClient("http://127.0.0.1:8001", transport=ok_transport),
    )
    ok_res = client.get("/health")
    assert ok_res.status_code == 200
    assert ok_res.json()["status"] == "ok"
    assert ok_res.json()["knowledge_brain"]["chunk_count"] == 9729

    def fail_handler(_req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(
        "app.api.routes.get_knowledge_client",
        lambda: KnowledgeBrainClient("http://127.0.0.1:8001", transport=httpx.MockTransport(fail_handler)),
    )
    deg_res = client.get("/health")
    assert deg_res.status_code == 200
    assert deg_res.json()["status"] == "degraded"
    assert deg_res.json()["knowledge_brain"]["reachable"] is False


def test_analyze_requirements_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    client = TestClient(app)

    mock_provider = MockLLMProvider(
        fixed_json={
            "summary": "Client needs CSV migration and custom CSS.",
            "requirements": [
                {
                    "requirement_id": "REQ-001",
                    "title": "CSV Member Migration",
                    "description": "Migrate 5,000 members via CSV.",
                    "priority": "must_have",
                    "category": "data_migration",
                    "assumptions": ["CSV includes valid emails"],
                    "ambiguities": [],
                    "speaker_evidence": "Client: Migrate 5,000 members via CSV",
                }
            ],
            "global_assumptions": [],
            "open_questions": [],
        }
    )
    monkeypatch.setattr(
        "app.api.routes.get_requirement_analyst",
        lambda: RequirementAnalystAgent(mock_provider),
    )

    payload = {
        "meeting_id": "mtg-api-1",
        "client_name": "Acme Directory",
        "meeting_title": "Discovery Call",
        "transcript_text": "Client: Migrate 5,000 members via CSV.",
    }
    res = client.post("/api/scope/analyze-requirements", json=payload)
    assert res.status_code == 200
    body = res.json()
    assert body["meeting_id"] == "mtg-api-1"
    assert body["original_transcript"] == payload["transcript_text"]
    assert len(body["requirements"]) == 1
    assert body["requirements"][0]["requirement_id"] == "REQ-001"

    # Blank transcript rejected with 422
    bad_res = client.post(
        "/api/scope/analyze-requirements",
        json={**payload, "transcript_text": "   "},
    )
    assert bad_res.status_code == 422

    # Missing LLM config -> 503 without exposing secrets
    class _MissingConfigProvider:
        provider_name = "gemini"
        model_name = "gemini-3.5-flash-lite"

        async def generate(self, prompt: str, *, system_prompt: str | None = None) -> str:
            raise LLMConfigurationError("missing key")

        async def generate_json(self, prompt: str, **_kwargs):
            raise LLMConfigurationError("missing key")

    monkeypatch.setattr(
        "app.api.routes.get_requirement_analyst",
        lambda: RequirementAnalystAgent(_MissingConfigProvider()),
    )
    cfg_res = client.post("/api/scope/analyze-requirements", json=payload)
    assert cfg_res.status_code == 503


def test_list_saved_proposals_endpoint(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    from datetime import datetime, timezone
    from app.models.scope import (
        ClientProposal,
        ExtractedRequirement,
        GenerateProposalResponse,
        RequirementAnalysisResult,
    )
    from app.storage.proposal_store import ProposalStore

    store = ProposalStore(tmp_path / "saved_proposals")
    monkeypatch.setattr("app.api.routes.get_proposal_store", lambda: store)
    client = TestClient(app)

    # Empty store returns total=0 cleanly
    empty_res = client.get("/api/scope/proposals")
    assert empty_res.status_code == 200
    assert empty_res.json() == {"total": 0, "proposals": []}

    sample = GenerateProposalResponse(
        meeting_id="mtg-list-1",
        original_transcript="Need 301 redirects.",
        extracted_requirements=RequirementAnalysisResult(
            meeting_id="mtg-list-1",
            client_name="Test Co",
            meeting_title="Discovery",
            original_transcript="Need 301 redirects.",
            summary="Summary",
            requirements=[
                ExtractedRequirement(
                    requirement_id="REQ-001",
                    title="301 Redirects",
                    description="Redirect rules",
                    priority="must_have",
                )
            ],
            provider="mock",
            model="mock-v1",
            analyzed_at=datetime.now(timezone.utc),
        ),
        proposal=ClientProposal(
            proposal_id="PROP-LIST-001",
            meeting_id="mtg-list-1",
            client_name="Test Co",
            project_overview="Overview",
            proposed_solution="Solution",
            estimated_development_effort="2 to 4 hours",
            total_min_hours=2.0,
            total_max_hours=4.0,
            generated_at=datetime.now(timezone.utc),
        ),
    )
    store.save(sample)

    pop_res = client.get("/api/scope/proposals")
    assert pop_res.status_code == 200
    data = pop_res.json()
    assert data["total"] == 1
    assert data["proposals"][0]["proposal_id"] == "PROP-LIST-001"
    assert data["proposals"][0]["requirements_count"] == 1
    assert data["proposals"][0]["approval_status"] == "pending_human_approval"
    assert data["proposals"][0]["auto_send_enabled"] is False

    detail_res = client.get("/api/scope/proposals/PROP-LIST-001")
    assert detail_res.status_code == 200
    assert detail_res.json()["meeting_id"] == "mtg-list-1"
    assert len(detail_res.json()["extracted_requirements"]["requirements"]) == 1

    missing_detail = client.get("/api/scope/proposals/PROP-UNKNOWN-999")
    assert missing_detail.status_code == 404


def test_human_proposal_review_decision_persistence_and_auto_send_disabled(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    from datetime import datetime, timezone
    from app.models.scope import (
        ClientProposal,
        ExtractedRequirement,
        GenerateProposalResponse,
        RequirementAnalysisResult,
    )
    from app.storage.proposal_store import ProposalStore

    store = ProposalStore(tmp_path / "review_proposals")
    monkeypatch.setattr("app.api.routes.get_proposal_store", lambda: store)
    client = TestClient(app)

    store.save(
        GenerateProposalResponse(
            meeting_id="mtg-rev-1",
            original_transcript="Need CSV import.",
            extracted_requirements=RequirementAnalysisResult(
                meeting_id="mtg-rev-1",
                client_name="Northstar",
                meeting_title="Discovery",
                original_transcript="Need CSV import.",
                summary="CSV import",
                requirements=[
                    ExtractedRequirement(
                        requirement_id="REQ-001",
                        title="CSV Import",
                        description="Import members via CSV",
                        priority="must_have",
                    )
                ],
                provider="mock",
                model="mock-v1",
                analyzed_at=datetime.now(timezone.utc),
            ),
            proposal=ClientProposal(
                proposal_id="PROP-REV-TEST-1",
                meeting_id="mtg-rev-1",
                client_name="Northstar",
                project_overview="Overview",
                proposed_solution="Solution",
                estimated_development_effort="2 to 4 hours",
                total_min_hours=2.0,
                total_max_hours=4.0,
                generated_at=datetime.now(timezone.utc),
            ),
        )
    )

    # Unknown proposal returns 404
    assert (
        client.post(
            "/api/scope/proposals/PROP-DOES-NOT-EXIST/decision",
            json={"decision": "approved"},
        ).status_code
        == 404
    )

    # Request changes -> persisted cleanly
    chg_res = client.post(
        "/api/scope/proposals/PROP-REV-TEST-1/decision",
        json={
            "decision": "changes_requested",
            "reviewer": "Alice Reviewer",
            "reviewer_notes": "Clarify CSV column mapping hours.",
        },
    )
    assert chg_res.status_code == 200
    assert chg_res.json()["approval_status"] == "changes_requested"
    assert chg_res.json()["auto_send_enabled"] is False

    # Approve -> persisted and auto_send_enabled remains False
    app_res = client.post(
        "/api/scope/proposals/PROP-REV-TEST-1/decision",
        json={
            "decision": "approved",
            "reviewer": "Alice Reviewer",
            "reviewer_notes": "Approved for manual delivery.",
        },
    )
    assert app_res.status_code == 200
    assert app_res.json()["approval_status"] == "approved"
    assert app_res.json()["auto_send_enabled"] is False

    # Reject -> supported too
    rej_res = client.post(
        "/api/scope/proposals/PROP-REV-TEST-1/decision",
        json={"decision": "rejected", "reviewer": "Bob Lead", "reviewer_notes": "Out of budget."},
    )
    assert rej_res.status_code == 200
    assert rej_res.json()["approval_status"] == "rejected"
    assert rej_res.json()["auto_send_enabled"] is False

    # Verify history and reload persistence via fresh ProposalStore
    reloaded = ProposalStore(tmp_path / "review_proposals")
    stored = reloaded.get("PROP-REV-TEST-1")
    assert stored is not None
    assert stored.proposal.approval_status == "rejected"
    assert stored.proposal.auto_send_enabled is False

    hist_res = client.get("/api/scope/proposals/PROP-REV-TEST-1/decisions")
    assert hist_res.status_code == 200
    assert [d["approval_status"] for d in hist_res.json()] == [
        "changes_requested",
        "approved",
        "rejected",
    ]
    summaries = client.get("/api/scope/proposals").json()["proposals"]
    assert summaries[0]["approval_status"] == "rejected"
    assert summaries[0]["latest_decision"]["reviewer"] == "Bob Lead"
