# Test & Evaluation Suites

- `integration/` — Stage 4 orchestrator tests verifying `scripts/start.py` central config, prerequisite/port checks, health polling, and fail-fast shutdown (`test_startup_orchestrator.py`).
- `evals/` — Shared evaluation harness across Knowledge Brain (`22` cases), Inbox Agent (`22` cases), and Meeting-to-Scope (`20` cases):
  - `datasets/` — Deterministic evaluation datasets (`knowledge_brain_eval.json`, `inbox_agent_eval.json`, `meeting_to_scope_eval.json`).
  - `retrieval/` — Unique-article `Precision@K`, `Recall@K`, and `MRR` calculators (`metrics.py`).
  - `correctness/` — Per-task groundedness, citation, escalation, injection-safety, scope-delta, estimate-validity, and approval-gate evaluators (`evaluator.py`).
  - `performance/` — Latency (`P50`/`P95`/`mean`) and nullable token/cost aggregators (`benchmarks.py`).
  - `runner.py` & `results/` — CLI runner (`--mode mock` / `--mode http`) and timestamped evaluation artifacts summarized in [EVALS.md](../EVALS.md).
