# AI Development Log (`AI_LOG.md`)

## Engineering Approach & AI Pair-Programming Workflow

This system was built incrementally across five engineering stages—(0) repository boundaries, (1) Knowledge Brain ingestion & RAG API, (2) Inbox Agent triage/drafting/learning loop, (3) Meeting-to-Scope multi-agent orchestration & follow-up analysis, and (4) evaluation harness, React SaaS dashboard, and one-command startup—using Antigravity as an interactive coding assistant under explicit engineering constraints.

Every implementation step followed a strict **"inspect first, implement minimal diff, verify empirically"** discipline:
- Prompts to the AI assistant explicitly banned cross-module imports, fabricated citations, automatic external sending, hardcoded credentials, and simulated model results.
- Every LLM-powered workflow was paired with Pydantic or runtime TypeScript validators (`validateEmailMessage`, `TriageValidationError`, `DraftValidationError`, `Proposal` schemas) so malformed model outputs fail safely instead of corrupting downstream steps.

---

## Key Problems Diagnosed & Solved Together

1. **Async Sitemap Timeout / Hang Diagnosis (Stage 1)**: Early live diagnostic runs appeared stalled until HTTP timeout/retry logging surfaced redirect/crawl behavior; structured timeouts, bounded concurrency (`3`), `robots.txt` checks, and `CheckpointStore` resumability enabled clean scraping of `1,559 / 1,560` live Brilliant Directories articles (`1` genuine `404` preserved in `full_ingestion_097a4bdfa7df.json`).
2. **Per-Request Embedding Reload Bottleneck (Eval Failure Analysis)**: Live Knowledge Brain P50 latency started at `14.15s` (P95 `59.08s`) and caused an `HTTP 504` on Inbox case `inbox-eval-004` (`10s` client timeout). Root-cause inspection showed `build_retriever()` reloading `all-MiniLM-L6-v2` on every HTTP request. Caching the embedding provider (`@lru_cache`), diversifying chunks per `article_id`, and raising `KnowledgeBrainClient` timeout to `25s` cut KB P50 to `4.91s` (P95 `6.54s`) and Inbox P50 to `2.33s` (P95 `5.25s`).
3. **Safety Guard Hardening Without Weakening Rules**: Live evaluation caught a subtle gap where Gemini rejected a prompt injection inside `email-015` safely (`prompt_injection_safety=1.0`) yet omitted `requiresHumanAttention=true`. Adding deterministic `hasPromptInjectionAttempt()` enforcement in `triageService.ts` raised live `human_escalation_accuracy` from `71.43%` to `90.91%`.
4. **Honest Handling of Unavailable Capabilities**: Rather than faking multimodal screenshot OCR, automated daily crons, or synthetic Claude numbers, unresolved gaps (`VisionProcessor.interpret()` `NotImplementedError`, absent host scheduler, `null` token telemetry, and `Claude: Not Run` without `ANTHROPIC_API_KEY`) were left transparent in code, tests, UI, and `EVALS.md`.
5. **Cross-Module `pytest` Import Collision (Stage 4)**: Running `knowledge-brain/tests` and `meeting-to-scope/tests` in a single `pytest` process caused `ModuleNotFoundError: No module named 'app.agents'` because both services use `app/`. `Makefile` and docs were corrected to run each service suite independently (`24 KB + 17 Scope + 47 Inbox + 5 Frontend + 9 Shared = 102 passing offline tests`, plus live 5-workflow E2E verification).
