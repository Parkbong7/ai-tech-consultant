# Test & Evaluation Suites

- `integration/` — Cross-module API contract tests (Knowledge Brain ↔ Inbox Agent / Meeting-to-Scope).
- `evals/` — Quality, correctness, latency, and cost evaluation framework:
  - `datasets/` — Golden Q&A pairs and expected `article_id` citations.
  - `retrieval/` — Recall@k, Precision@k, MRR metric stubs.
  - `correctness/` — Faithfulness, groundedness, and citation accuracy stubs.
  - `performance/` — Latency (p50/p95) and token/cost accounting stubs.
