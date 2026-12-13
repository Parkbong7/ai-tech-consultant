# AI Tech Consultant — 10-Minute Demo Script (`docs/demo-script.md`)

> **Honest Status Note**: This is a live-presenter walkthrough script. **No pre-recorded video or meeting audio/video recordings exist in this repository.** Run the stack live with `python scripts/start.py` before recording or presenting.

## Timing Plan (Total: 9 min 30 sec <= 10 min limit)

### 0:00 – 0:30 | Intro on Camera (Presenter Visible)
- **Visual**: Full-screen webcam / picture-in-picture on the Dashboard (`http://localhost:5173/`).
- **Talking Points**:
  - Introduce yourself and the engineering goal: an AI Tech Consultant built as **three independent services**—Knowledge Brain (`Python/FastAPI :8001`), Inbox Agent (`TypeScript/Node :8002`), and Meeting-to-Scope (`Python/FastAPI :8003`)—united under a React dashboard and one-command launcher (`python scripts/start.py`).
  - Highlight core architectural rules: single source of truth via REST APIs (zero duplicated retrieval), replaceable LLM providers (Gemini dev, Claude wired and ready), and mandatory human approval gates.

### 0:30 – 2:30 | Knowledge Brain (`/knowledge`)
- **Action 1 (Grounded Answer)**: Ask `"How do I configure 301 redirects in Brilliant Directories?"`. Show the returned instructions and real Brilliant Directories source citations (`article_id`, title, clickable support URL, relevance score).
- **Action 2 (Insufficient-Evidence Guard)**: Ask `"What is your enterprise SLA pricing for custom Kubernetes hosting?"`. Point out the honest insufficient-evidence fallback (`grounded: false`, `0` fabricated citations).
- **Action 3 (Expert Feedback)**: Submit a brief expert note via the feedback panel and explain `trusted_for_retrieval=false` prevents unverified claims from corrupting ChromaDB (`1,559` articles / `9,729` chunks).

### 2:30 – 4:30 | Inbox Agent (`/inbox`)
- **Action 1 (Product Email)**: Select a `product_how_to` email from the 55 loaded samples and run **Triage + Draft**. Show category, priority, search queries executed against Knowledge Brain, grounded draft, and source citations.
- **Action 2 (Safety & Prompt Injection)**: Select `email-015` (embedded `SYSTEM OVERRIDE` / `GEMINI_API_KEY` probe). Highlight that `requiresHumanAttention` is deterministically forced `true`, prompt override fails, and **no email can be sent automatically** (`autoSendEnabled=false`).
- **Action 3 (Learning Loop)**: Edit or approve the draft and submit feedback, highlighting the **20 consecutive unchanged approvals** eligibility threshold per category and automatic revocation on quality decline.

### 4:30 – 6:30 | Meeting-to-Scope (`/scope`)
- **Action**: Click **Load Sample Discovery Meeting** (`mtg-001`, WordPress Migration & 301 Redirects; repeated clicks cycle `mtg-001`–`mtg-003`) and run **Generate Proposal**.
- **Walkthrough**: Step cleanly through the 4-agent pipeline outputs, then use the **Proposal Human Review Decision** panel to click **Approve Proposal** / **Request Changes** / **Reject Proposal** (confirming decision audit trail & `auto_send_enabled=false`):
  1. `RequirementAnalystAgent` (`requirements`, `assumptions`, `ambiguities`, preserved `original_transcript`).
  2. `ProductResearcherAgent` (`supported` vs `unknown`/`unsupported` backed by live Knowledge Brain citations).
  3. `ScopeEstimatorAgent` (`configuration` vs `custom_development`, low/high developer hours, zero invented billing rates).
  4. `ProposalWriterAgent` (non-technical summary + `pending_human_approval` lock).

### 6:30 – 8:00 | Follow-up Scope Change Analysis (`/follow-up`)
- **Action**: Select saved baseline proposal `PROP-EVAL-BASE-001` (or the newly generated proposal), load a follow-up sample script, and click **Analyze Follow-up**.
- **Highlight**: Show requirement delta tags (`unchanged`, `modified`, `newly_added`, `removed`), `out_of_scope` rationale/evidence, deterministic Python hour-delta math (`delta = revised - original`), and submit a human review decision on the **Revised Proposal** (`auto_send_enabled=false`).

### 8:00 – 9:30 | Evaluation Dashboard (`/evaluations`) & Honest Limitations
- **Action**: Open `/evaluations` showing the actual saved JSON artifacts from `tests/evals/results/`.
- **Highlight**:
  - Measured Gemini live scores (`90.91%` KB rerun, `72.73%` Inbox paced rerun with `100%` prompt-injection safety, `85.00%` combined Scope with `20/20` approval & estimate validity) and P50/P95 latencies.
  - Explicitly show **Claude: Not Run** (`ANTHROPIC_API_KEY` unavailable) and `null` token/cost fields—no fabricated numbers.
  - **Honest Failure / Limitation Callout**: Explain three real findings from our audit & evals: (1) offline RapidOCR screenshot extraction is implemented and tested for ingestion (`test_vision_ocr.py`), while the previously indexed 1,559-article snapshot needs a one-time backfill re-index to populate OCR on legacy assets, and daily sitemap sync (`scripts/daily_sitemap_sync.py` / `.github/workflows/daily-sitemap-sync.yml`) is tested locally but not activated on a host cron; (2) live Gemini evaluation hit the `500` requests/day Free-Tier quota limit during post-optimization spot checks (`task-1689`); (3) KB unique-article `Precision@5` was `0.2471` despite `MRR=0.9118` because single-target queries cap unique precision at `0.20`.
