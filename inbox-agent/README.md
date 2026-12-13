# Inbox Agent (TypeScript + Node.js)

Independent TypeScript service (`http://localhost:8002`) for email triage, Knowledge-Brain-grounded reply drafting, prompt-injection defense, and persistent human-feedback learning.

## Implemented Components
- **Knowledge Brain HTTP Client (`src/clients/knowledgeBrainClient.ts`):** Queries `KNOWLEDGE_BRAIN_API_URL` (`/api/knowledge/health`, `/api/knowledge/search`, `/api/knowledge/ask`) with `25s` timeouts.
- **Triage & Grounded Drafting (`src/services/triageService.ts`, `draftService.ts`):** Classifies 7 categories and 4 priorities, forces human review on prompt-injection patterns/billing/sales/urgent/vague inputs, skips spam, attaches KB citations, and enforces `autoSendEnabled=false`.
- **Feedback Learning Loop (`src/services/feedbackService.ts`):** Stores approvals/edits in `data/sync/inbox_feedback.json`, grants `autonomyEligible=true` per category only after **20 consecutive unchanged approvals** with stable quality, resets streaks on edits, and revokes eligibility on quality decline without enabling automatic sending.
- **REST API (`src/api/routes.ts`):** `/health`, `/api/inbox/samples`, `/api/inbox/triage`, `/api/inbox/draft`, `/api/inbox/process`, `/api/inbox/feedback`, `/api/inbox/feedback/stats`.

## Running & Testing
```powershell
npm --prefix inbox-agent run build
npm --prefix inbox-agent start
npm --prefix inbox-agent test
```
