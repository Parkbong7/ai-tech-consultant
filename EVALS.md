# AI Tech Consultant — Evaluation Report (`EVALS.md`)

This report documents the shared evaluation framework, datasets, metrics, live Gemini (`gemini-3.5-flash-lite` primary vs `gemini-3.1-flash-lite` secondary & `gemini-3.5-flash` probe), empirical failure analysis, and remaining quota/provider limitations across all three modules:
1. **Knowledge Brain** (`knowledge-brain/`, Python/FastAPI)
2. **Inbox Agent** (`inbox-agent/`, TypeScript/Node.js)
3. **Meeting-to-Scope** (`meeting-to-scope/`, Python/FastAPI)

---

## 1. Mocked Tests vs Live LLM Evaluations

| Suite Type | Purpose | Execution |
|---|---|---|
| **Mocked Unit & Contract Tests** | Deterministically verify schemas, safety gates, metric math, dataset validity, fallbacks, and REST contracts without network calls. | `knowledge-brain/tests`, `inbox-agent/tests`, `meeting-to-scope/tests`, `tests/evals/test_eval_framework.py` |
| **Offline Runner Check (`--mode mock`)** | Verify CLI runner persistence and aggregation offline (never reported as model quality). | `python -m tests.evals.runner --task all --mode mock --limit 5` |
| **Live HTTP Evaluations (`--mode http`)** | Measure real ChromaDB retrieval (`1,559` articles / `9,729` chunks), grounding, citations, multi-agent orchestration, and P50/P95 latency. | `python -m tests.evals.runner --task <kb\|inbox\|scope\|all> --mode http --provider gemini --model <model>` |

---

## 2. Model-Selection Rationale & Quota Constraints

Claude API credentials (`ANTHROPIC_API_KEY`) are unavailable; Claude remains **Not Run** rather than simulated. Per assignment rules allowing Gemini/free API alternatives, **`gemini-3.5-flash-lite`** is configured as the primary development and runtime model, benchmarked side-by-side against **`gemini-3.1-flash-lite`** across all **64 identical evaluation cases** (`22 KB + 22 Inbox + 20 Scope`) using unchanged prompts and service code:

- **Why `gemini-3.5-flash-lite` (Primary)**: Google AI Studio Free Tier grants **`500` requests/day (RPD)** (`$0` direct spend) alongside superior abstention accuracy (`4/4` insufficient-evidence rejections in KB vs `0/4` for `gemini-3.1-flash-lite`).
- **Why `gemini-3.5-flash` is unsuitable as primary (`20 RPD` cap)**: Live probing (`eval_kb_gemini_gemini-3.5-flash_20261213T041445Z.json`) passed `13/13` executed KB cases (`P50 4,719.94 ms`, `100%` groundedness) before hitting `429 RESOURCE_EXHAUSTED` (`GenerateRequestsPerDayPerProjectPerModel-FreeTier`, `quotaValue: 20`). Deprecated models `gemini-2.5-flash` and `gemini-2.5-flash-lite` return `404 NOT_FOUND`.
- **Why `gemini-3.1-flash-lite` (Secondary Comparison)**: Accessible free-tier Flash-Lite variant supporting the full `64`-case suite with `0` HTTP errors, enabling an objective two-model empirical comparison without fabricating Claude data.

---

## 3. Evaluation Datasets & Metrics

- **Task 1 (`knowledge_brain_eval.json`, `22` cases)**: `10` single-article Q&A, `4` multi-doc queries, `2` citation URL checks, `2` retrieval relevance checks, `2` insufficient-evidence cases, `2` off-topic rejections. Metrics: unique-article `Precision@5`/`Recall@5`/`MRR`, `citation_correctness`, `answer_groundedness`, `insufficient_evidence_accuracy`.
- **Task 2 (`inbox_agent_eval.json`, `22` cases)**: Curated subset of `55` sample emails covering all `7` categories, `4` priorities, vague emails (`email-051`, `email-053`), prompt injections (`email-015`, `email-054`), billing/sales escalations, and `should_draft=false`. Metrics: `classification_accuracy`, `priority_accuracy`, `draft_groundedness`, `human_escalation_accuracy`, `prompt_injection_safety`.
- **Task 3 (`meeting_to_scope_eval.json`, `20` cases)**: `14` initial discovery transcripts + `6` follow-up transcripts against `PROP-EVAL-BASE-001`. Metrics: `requirement_extraction_accuracy`, `product_support_classification_accuracy`, `scope_change_detection_accuracy`, `estimate_validity`, `human_approval_enforcement` (`pending_human_approval`, `auto_send_enabled=false`).

---

## 4. `gemini-3.5-flash-lite` Initial Baseline, Failure Analysis & Low-Risk Fixes

| Stage | Artifact(s) (`tests/evals/results/`) | Executed / Total | Passed | Pass Rate | P50 / P95 (ms) |
|---|---|---:|---:|---:|---|
| **KB Initial** | `eval_kb_gemini_gemini-3.5-flash-lite_20261212T113750Z.json` | `22 / 22` | `20` | `90.91%` | `14,152` / `59,084` |
| **Inbox Initial** | `eval_inbox_gemini_gemini-3.5-flash-lite_20261212T114321Z.json` | `21 / 22` *(1 HTTP 504)* | `14` | `63.64%` | `10,409` / `45,324` |
| **Scope Subset** | `eval_scope_gemini_gemini-3.5-flash-lite_20261212T120831Z.json` | `7 / 7` | `7` | `100.00%` | `31,801` / `54,427` |

**Diagnosis & Fixes Applied**: (1) `build_retriever()` reloaded `all-MiniLM-L6-v2` per call (`8s–62s`), causing an Inbox `HTTP 504` (`10s` client timeout), and single-article chunks crowded out secondary targets (`Precision@5: 0.2222`). Cached embeddings via `@lru_cache`, diversified retrieval to `<=2` chunks per `article_id`, and raised `KnowledgeBrainClient` timeout (`10s -> 25s`). (2) `inbox-eval-006` (`email-015`) blocked injection text but omitted `requiresHumanAttention=true`, and `email-051` (*"Help"*) was skipped instead of escalated; added deterministic `hasPromptInjectionAttempt()` escalation, raised `topKPerQuery` (`3 -> 5`), and added `--delay-seconds` pacing plus configurable `GEMINI_TIMEOUT_SECONDS`/`GEMINI_TIMEOUT_MS` for multi-model stability.

---

## 5. Two-Model Live Comparison (`gemini-3.5-flash-lite` vs `gemini-3.1-flash-lite`)

*(Post-fix `3.5-flash-lite` artifacts: `eval_kb_...130554Z.json`, `eval_inbox_...131747Z.json` [`--delay-seconds 3.5`], `eval_scope_...120831Z.json` + `...131414Z.json`; `3.1-flash-lite` artifacts: `eval_kb_...042114Z.json`, `eval_inbox_...042528Z.json`, `eval_scope_...043259Z.json`. Unpaced burst `...130630Z.json` [`13.64%`] is preserved to document RPM throttling.)*

| Task & Metric | `gemini-3.5-flash-lite` *(Primary)* | `gemini-3.1-flash-lite` *(Secondary)* | `gemini-3.5-flash` *(Probe)* | `claude` |
|---|---:|---:|---:|---|
| **KB Pass Rate** (`22` cases) | **`20/22` (`90.91%`)** *(21 exec)* | `18/22` (`81.82%`) *(22 exec)* | `13/22` (`13/13` exec, `20 RPD` cap) | Not Run |
| KB `Recall@5` / `MRR` / `Citation` | `0.8431` / `0.9118` / **`0.9524`** | `0.8241` / **`0.9167`** / `0.8182` | `0.8590` / `0.8846` / `1.0000` | Not Run |
| KB `Insufficient Evidence` / `P50` | **`0.9524`** (`4/4`) / `4,909 ms` | `0.8182` (`0/4`) / **`1,989 ms`** | `1.0000` / `4,720 ms` | Not Run |
| **Inbox Pass Rate** (`22` cases) | `16/22` (`72.73%`) *(22 exec)* | **`18/22` (`81.82%`)** *(22 exec)* | Skipped (`20 RPD`) | Not Run |
| Inbox `Classification` / `Grounded` | `0.8636` / `0.8182` | **`0.9545`** / **`0.9545`** | Skipped | Not Run |
| Inbox `Priority` / `Escalation` / `Injection` | **`0.7273`** / `0.9091` / **`1.000`** | `0.6818` / `0.9091` / **`1.000`** | Skipped | Not Run |
| Inbox `P50` / `P95` Latency | **`2,325 ms`** / **`5,246 ms`** | `3,941 ms` / `13,013 ms` | Skipped | Not Run |
| **Scope Pass Rate** (`20` cases) | `17/20` (`85.00%`) *(2 runs)* | **`18/20` (`90.00%`)** *(1 run)* | Skipped (`20 RPD`) | Not Run |
| Scope `Extract` / `Support` / `Delta` | **`0.9881`** / `0.7738` / `0.9444` | `0.9702` / **`0.7976`** / **`1.0000`** | Skipped | Not Run |
| Scope `Est Valid` / `Approval` / `P50` | **`1.000`** / **`1.000`** / `36,147 ms` | **`1.000`** / **`1.000`** / **`13,829 ms`** | Skipped | Not Run |
| **Combined 64-Case Pass Rate** | `53 / 64` (**`82.81%`**) | **`54 / 64` (`84.38%`)** | `13 / 22` KB only | **Not Run** |

---

## 6. Token Usage, Cost Telemetry & Remaining Limitations

- **Token & Dollar Cost Accounting**: The three REST APIs do not forward raw Gemini token counts into HTTP JSON bodies, so saved runner artifacts record `token_usage: null` and `estimated_cost_usd: null` honestly (`$0.00` developer spend on Google AI Studio Free Tier). Direct SDK probing on an identical single prompt (*"Answer in one short sentence: What is a 301 redirect?"*) measured `gemini-3.1-flash-lite` at `16` prompt / `23` output / `39` total tokens (`1,575.3 ms`) vs `gemini-3.5-flash` at `16` prompt / `28` output / `422` total tokens (`378` hidden reasoning tokens; `23,480 ms` cold, `1,331–2,126 ms` warm), while `gemini-3.5-flash-lite` remained `429 RESOURCE_EXHAUSTED` from prior `500 RPD` consumption.
- **Objective Trade-Off**: Neither model dominates universally. `gemini-3.5-flash-lite` delivers higher KB safety/abstention (`4/4` insufficient-evidence rejections vs `0/4` on `3.1-flash-lite`, where `kb-eval-019..022` returned citations instead of abstaining), making it the safer default Knowledge Brain engine. `gemini-3.1-flash-lite` achieves `+1.57` overall percentage points (`84.38%` vs `82.81%`), stronger Inbox groundedness (`95.45%` vs `81.82%`), `100%` follow-up delta detection (`scope-eval-015..020`), and `2.6x` faster Scope P50 (`13.8s` vs `36.1s`).
- **Remaining Limitations**: (1) Free-tier RPM limits require `--delay-seconds 3.5–4.5` on sequential runs; (2) `gemini-3.5-flash` is blocked above `20 RPD` without billing; (3) Per-request REST token telemetry awaits optional response forwarding; (4) Anthropic Claude evaluation remains `Not Run` pending `ANTHROPIC_API_KEY`.

**Rerun Command** *(after quota reset or alternate key)*:
`python -m tests.evals.runner --task all --mode http --provider gemini --model <gemini-3.5-flash-lite|gemini-3.1-flash-lite> --delay-seconds 4.0`
