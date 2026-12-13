# Meeting-to-Scope Multi-Agent System (Python)

Independent FastAPI service that converts client discovery meeting transcripts into structured requirements, Knowledge Brain product research, scope items, developer estimates, and approval-gated client proposals.

## Architecture & Implemented Agents
- **Typed Domain Models (`app/models/scope.py`):** Pydantic models for transcripts, extracted requirements, Knowledge Brain research findings, scope items, developer estimates, non-technical client proposals, and mandatory human approval status.
- **Knowledge Brain Client (`app/clients/knowledge_brain_client.py`):** Async `httpx` client calling `http://127.0.0.1:8001` (`/api/knowledge/health`, `/api/knowledge/search`, `/api/knowledge/ask`).
- **Replaceable LLM Providers (`app/providers/`):** Gemini (`google-genai`), Mock, and Claude placeholder selected via `LLM_PROVIDER` in the root `.env`.
- **Sequential 4-Agent Orchestrator (`app/orchestrator.py`):**
  1. **Requirement Analyst (`app/agents/requirement_analyst.py`):** Extracts structured requirements, priorities, assumptions, and ambiguities while preserving the original transcript.
  2. **Product Researcher (`app/agents/product_researcher.py`):** Queries Knowledge Brain per requirement and classifies support as `supported`, `partially_supported`, `unsupported`, or `unknown` with grounded article citations.
  3. **Scope Estimator (`app/agents/scope_estimator.py`):** Converts requirements and research findings into `configuration` vs `custom_development` scope items and low/high hour ranges without inventing prices or rates.
  4. **Proposal Writer (`app/agents/proposal_writer.py`):** Produces a non-technical client proposal with mandatory `approval_status="pending_human_approval"`, `requires_human_approval=True`, and `auto_send_enabled=False`.
- **Follow-up Scope Change Detection (`app/agents/follow_up_analyst.py` & `app/storage/proposal_store.py`):** Compares initial saved proposals against follow-up meeting transcripts (`unchanged`, `modified`, `newly_added`, `removed`), verifies changed requests against Knowledge Brain, detects `out_of_scope` requests with mandatory evidence, deterministically recalculates hour deltas, and produces a human-approval-gated `RevisedProposal`.
- **FastAPI Endpoints (`app/api/routes.py`):**
  - `GET /health`
  - `POST /api/scope/analyze-requirements`
  - `POST /api/scope/generate-proposal`
  - `POST /api/scope/analyze-follow-up`
  - `GET /api/scope/proposals`, `GET /api/scope/proposals/{proposal_id}`
  - `POST /api/scope/proposals/{proposal_id}/decision`, `GET /api/scope/proposals/{proposal_id}/decisions` (`approved`, `changes_requested`, `rejected`; client sending disabled)

## Running Locally

Start the service from `meeting-to-scope/`:
```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8003 --reload
```

## Running Unit Tests

From the repository root (or inside `meeting-to-scope/`):
```powershell
pytest meeting-to-scope/tests -v
```

## Real Integration Test Procedure (Live Knowledge Brain + Gemini)

1. Ensure the root `.env` contains `LLM_PROVIDER=gemini`, `GEMINI_API_KEY=<your-key>`, and `KNOWLEDGE_BRAIN_API_URL=http://127.0.0.1:8001`.
2. In terminal 1, start the Knowledge Brain API:
   ```powershell
   cd knowledge-brain
   uvicorn app.main:app --host 127.0.0.1 --port 8001
   ```
3. In terminal 2, start the Meeting-to-Scope API:
   ```powershell
   cd meeting-to-scope
   uvicorn app.main:app --host 127.0.0.1 --port 8003
   ```
4. Verify Knowledge Brain connectivity via `GET http://127.0.0.1:8003/health` (expect `"status": "ok"` and `"reachable": true`).
5. Submit the first meeting object from `data/samples/meetings/sample_discovery_meeting.json` to `POST http://127.0.0.1:8003/api/scope/generate-proposal`:
   ```powershell
   $payload = (Get-Content "data/samples/meetings/sample_discovery_meeting.json" -Raw | ConvertFrom-Json)[0] | ConvertTo-Json -Depth 5
   Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8003/api/scope/generate-proposal" -ContentType "application/json" -Body $payload | ConvertTo-Json -Depth 8
   ```
6. Verify the response contains the preserved `original_transcript`, extracted requirements, `product_research` findings with real Knowledge Brain `citations` (and `unknown` for unsupported/unverified asks), `scope_items` split by `configuration` vs `custom_development`, `estimates` with `max_hours >= min_hours`, and `proposal.approval_status == "pending_human_approval"` with `requires_human_approval == true` and `auto_send_enabled == false`.
