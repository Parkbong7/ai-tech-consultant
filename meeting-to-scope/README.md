# Meeting-to-Scope Multi-Agent System (Python)

Independent FastAPI service that converts client discovery meeting transcripts into structured requirements, Knowledge Brain product research, scope items, developer estimates, and approval-gated client proposals.

## Phase 1 Scope (Implemented)
- **Typed Domain Models (`app/models/scope.py`):** Pydantic models for transcripts, extracted requirements, product research findings, scope items, developer estimates, proposals, and mandatory human approval status.
- **Knowledge Brain Client (`app/clients/knowledge_brain_client.py`):** Async `httpx` client calling `http://127.0.0.1:8001` (`/api/knowledge/health`, `/api/knowledge/search`, `/api/knowledge/ask`).
- **Replaceable LLM Providers (`app/providers/`):** Gemini (`google-genai`), Mock, and Claude placeholder selected via `LLM_PROVIDER` in the root `.env`.
- **Requirement Analyst Agent (`app/agents/requirement_analyst.py`):** Extracts structured requirements, priorities, assumptions, and ambiguities while preserving the original transcript and falling back safely on invalid LLM JSON.
- **FastAPI Endpoints (`app/api/routes.py`):** `GET /health` and `POST /api/scope/analyze-requirements`.
- **Phase 2 Placeholders:** `product_researcher.py`, `scope_estimator.py`, and `proposal_writer.py`.

## Running Locally

Start the service from `meeting-to-scope/`:
```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8003 --reload
```

## Running Tests

From the repository root (or inside `meeting-to-scope/`):
```powershell
pytest meeting-to-scope/tests -v
```
