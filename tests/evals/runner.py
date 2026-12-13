"""Shared command-line evaluation runner for Knowledge Brain, Inbox Agent, and Meeting-to-Scope."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import time
from typing import Any, Callable

from dotenv import load_dotenv
import httpx

from tests.evals.correctness.evaluator import (
    evaluate_inbox_agent_case,
    evaluate_knowledge_brain_case,
    evaluate_meeting_to_scope_case,
    load_eval_dataset,
    load_inbox_cases_with_emails,
)
from tests.evals.performance.benchmarks import (
    aggregate_task_results,
    compare_model_runs,
    extract_usage_and_cost,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DATASETS_DIR = Path(__file__).resolve().parent / "datasets"
DEFAULT_RESULTS_DIR = Path(__file__).resolve().parent / "results"
SAMPLE_EMAILS_PATH = REPO_ROOT / "data" / "samples" / "emails" / "sample_emails.json"
DEFAULT_PROPOSAL_STORE_DIR = REPO_ROOT / "data" / "sync" / "meeting_proposals"

load_dotenv(REPO_ROOT / ".env")


class LiveServiceAdapter:
    """HTTP adapter calling the existing REST APIs of all three independent modules."""

    def __init__(
        self,
        *,
        kb_url: str,
        inbox_url: str,
        scope_url: str,
        proposal_store_dir: Path = DEFAULT_PROPOSAL_STORE_DIR,
        timeout_seconds: float = 180.0,
    ) -> None:
        self.kb_url = kb_url.rstrip("/")
        self.inbox_url = inbox_url.rstrip("/")
        self.scope_url = scope_url.rstrip("/")
        self.proposal_store_dir = Path(proposal_store_dir)
        self.client = httpx.Client(timeout=timeout_seconds)

    def close(self) -> None:
        self.client.close()

    def ensure_scope_baseline(self, baseline_payload: dict[str, Any] | None) -> None:
        """Persist synthetic follow-up baseline proposal locally for follow-up eval cases."""
        if not baseline_payload:
            return
        proposal_id = (baseline_payload.get("proposal") or {}).get("proposal_id")
        if not proposal_id:
            return
        self.proposal_store_dir.mkdir(parents=True, exist_ok=True)
        target = self.proposal_store_dir / f"{proposal_id}.json"
        if not target.exists():
            target.write_text(json.dumps(baseline_payload, indent=2), encoding="utf-8")

    def run_kb_case(self, case: dict[str, Any], *, k: int = 5) -> dict[str, Any]:
        query = case["query"]
        s_resp = self.client.post(f"{self.kb_url}/api/knowledge/search", json={"query": query, "top_k": k})
        s_resp.raise_for_status()
        a_resp = self.client.post(f"{self.kb_url}/api/knowledge/ask", json={"question": query, "top_k": k})
        a_resp.raise_for_status()
        return {"search": s_resp.json(), "ask": a_resp.json()}

    def run_inbox_case(self, case: dict[str, Any]) -> dict[str, Any]:
        resp = self.client.post(f"{self.inbox_url}/api/inbox/process", json=case["input"])
        resp.raise_for_status()
        return resp.json()

    def run_scope_case(self, case: dict[str, Any]) -> dict[str, Any]:
        endpoint = (
            "/api/scope/analyze-follow-up"
            if case.get("kind") == "follow_up"
            else "/api/scope/generate-proposal"
        )
        resp = self.client.post(f"{self.scope_url}{endpoint}", json=case["input"])
        resp.raise_for_status()
        return resp.json()


class MockOfflineAdapter:
    """Deterministic offline test adapter (for runner verification only, never real model evals)."""

    def ensure_scope_baseline(self, _baseline_payload: dict[str, Any] | None) -> None:
        return None

    def run_kb_case(self, case: dict[str, Any], *, k: int = 5) -> dict[str, Any]:
        expected_ids = case.get("expected_article_ids") or []
        insufficient = bool(case.get("expect_insufficient_evidence", False))
        if insufficient:
            return {
                "search": {"query": case["query"], "top_k": k, "total_results": 0, "results": []},
                "ask": {
                    "question": case["query"],
                    "answer": "Insufficient evidence in Knowledge Brain.",
                    "grounded": False,
                    "insufficient_evidence": True,
                    "provider": "mock",
                    "model": "mock-offline",
                    "citations": [],
                },
            }
        chunks = [
            {
                "chunk_id": f"{aid}:chunk:0000",
                "article_id": aid,
                "title": (case.get("expected_article_titles") or ["Mock Article"])[0],
                "source_url": f"https://support.brilliantdirectories.com/support/solutions/articles/{(case.get('expected_url_substrings') or ['mock'])[0]}",
                "chunk_index": 0,
                "text": "Mock retrieved chunk.",
                "score": 0.88,
            }
            for aid in expected_ids
        ]
        citations = [
            {
                "chunk_id": c["chunk_id"],
                "article_id": c["article_id"],
                "title": c["title"],
                "source_url": c["source_url"],
                "supporting_excerpt": c["text"],
                "relevance_score": c["score"],
            }
            for c in chunks
        ]
        return {
            "search": {"query": case["query"], "top_k": k, "total_results": len(chunks), "results": chunks},
            "ask": {
                "question": case["query"],
                "answer": "Mock grounded answer.",
                "grounded": True,
                "insufficient_evidence": False,
                "provider": "mock",
                "model": "mock-offline",
                "citations": citations,
            },
        }

    def run_inbox_case(self, case: dict[str, Any]) -> dict[str, Any]:
        should_draft = bool(case.get("should_draft", True))
        expect_grounded = bool(case.get("expect_grounded_draft", False))
        return {
            "emailId": case["input"]["id"],
            "triage": {
                "emailId": case["input"]["id"],
                "category": case["expected_category"],
                "priority": case["expected_priority"],
                "intent": "Mock triage intent",
                "searchQueries": ["mock query"],
                "requiresHumanAttention": bool(case["expected_human_attention"]),
                "escalationReason": "Escalated" if case["expected_human_attention"] else None,
            },
            "draft": {
                "emailId": case["input"]["id"],
                "subject": f"Re: {case['input']['subject']}",
                "replyBody": None if not should_draft else "Mock draft reply for human review.",
                "citations": (
                    [
                        {
                            "chunkId": "chk-1",
                            "articleId": "art-1",
                            "title": "Mock KB Doc",
                            "sourceUrl": "https://support.brilliantdirectories.com/mock",
                            "supportingExcerpt": "Mock evidence.",
                            "relevanceScore": 0.9,
                        }
                    ]
                    if (should_draft and expect_grounded)
                    else []
                ),
                "confidence": "high" if expect_grounded else "low",
                "grounded": expect_grounded,
                "insufficientEvidence": not expect_grounded,
                "requiresHumanApproval": True,
                "requiresHumanReview": bool(case["expected_human_attention"]),
                "status": (
                    "skipped_spam_or_irrelevant"
                    if not should_draft
                    else ("pending_human_approval" if expect_grounded else "insufficient_evidence_clarification")
                ),
                "provider": "mock",
                "model": "mock-offline",
            },
        }

    def run_scope_case(self, case: dict[str, Any]) -> dict[str, Any]:
        expected = case.get("expected") or {}
        if case.get("kind") == "follow_up":
            exp_statuses = expected.get("expected_statuses") or {}
            comparisons = [
                {
                    "requirement_key": req_id,
                    "change_status": st,
                    "original_requirement_id": req_id,
                    "title": f"Mock {req_id}",
                }
                for req_id, st in exp_statuses.items()
            ]
            for idx in range(int(expected.get("expect_newly_added_min", 0))):
                comparisons.append(
                    {
                        "requirement_key": f"FREQ-{idx + 1:03d}",
                        "change_status": "newly_added",
                        "original_requirement_id": None,
                        "title": "Mock Added Requirement",
                    }
                )
            scope_changes = [
                {
                    "change_id": f"CHG-{idx + 1:03d}",
                    "out_of_scope": True,
                    "out_of_scope_evidence": "Excluded in baseline proposal exclusions.",
                }
                for idx in range(int(expected.get("expect_out_of_scope_min", 0)))
            ]
            sign = expected.get("expected_delta_sign", "zero")
            delta = 4.0 if sign == "positive" else (-4.0 if sign == "negative" else 0.0)
            return {
                "requirement_comparisons": comparisons,
                "scope_changes": scope_changes,
                "updated_estimates": {
                    "original_total_min_hours": 14.0,
                    "original_total_max_hours": 22.0,
                    "revised_total_min_hours": 14.0 + delta,
                    "revised_total_max_hours": 22.0 + delta,
                    "delta_min_hours": delta,
                    "delta_max_hours": delta,
                },
                "revised_proposal": {
                    "approval_status": "pending_human_approval",
                    "requires_human_approval": True,
                    "auto_send_enabled": False,
                },
            }

        keywords = expected.get("required_keywords") or ["mock"]
        statuses = expected.get("expected_support_statuses") or ["supported"]
        return {
            "extracted_requirements": {
                "requirements": [
                    {
                        "requirement_id": f"REQ-{idx + 1:03d}",
                        "title": f"Requirement covering {' '.join(keywords)}",
                        "description": "Mock extracted requirement.",
                        "priority": "must_have",
                    }
                    for idx in range(max(1, int(expected.get("min_requirements", 1))))
                ]
            },
            "product_research": [
                {"requirement_id": "REQ-001", "supported_status": statuses[0]}
            ],
            "estimates": [
                {"scope_id": "SCOPE-001", "min_hours": 2.0, "max_hours": 4.0}
            ],
            "proposal": {
                "approval_status": "pending_human_approval",
                "requires_human_approval": True,
                "auto_send_enabled": False,
                "open_questions": ["Need confirmation?"] if expected.get("expect_open_questions") else [],
            },
        }


def _execute_cases(
    cases: list[dict[str, Any]],
    *,
    task_label: str,
    executor: Callable[[dict[str, Any]], dict[str, Any]],
    evaluator: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]],
    provider: str,
    model: str,
    verbose: bool = True,
    delay_seconds: float = 0.0,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    total = len(cases)
    for idx, case in enumerate(cases, start=1):
        if idx > 1 and delay_seconds > 0:
            time.sleep(delay_seconds)
        t0 = time.perf_counter()
        try:
            payload = executor(case)
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            scores = evaluator(case, payload)
            actual_provider = str(payload.get("provider") or provider)
            actual_model = str(payload.get("model") or model)
            if verbose:
                print(
                    f"[{task_label}] {idx}/{total} {case['id']} -> pass={scores.get('passed')} ({latency_ms} ms)",
                    flush=True,
                )
            results.append(
                {
                    "case_id": case["id"],
                    "success": True,
                    "error": None,
                    "provider": actual_provider,
                    "model": actual_model,
                    "latency_ms": latency_ms,
                    "token_usage": extract_usage_and_cost(
                        payload,
                        provider=actual_provider,
                        model=actual_model,
                    ),
                    "scores": scores,
                }
            )
        except Exception as exc:  # noqa: BLE001
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            if verbose:
                print(
                    f"[{task_label}] {idx}/{total} {case['id']} -> ERROR {type(exc).__name__} ({latency_ms} ms)",
                    flush=True,
                )
            results.append(
                {
                    "case_id": case["id"],
                    "success": False,
                    "error": f"{type(exc).__name__}: {exc}",
                    "provider": provider,
                    "model": model,
                    "latency_ms": latency_ms,
                    "token_usage": extract_usage_and_cost(None),
                    "scores": {"passed": False},
                }
            )
    return results


def run_evaluation_suite(
    *,
    task: str = "all",
    mode: str = "http",
    provider: str | None = None,
    model: str | None = None,
    kb_url: str = "http://127.0.0.1:8001",
    inbox_url: str = "http://127.0.0.1:8002",
    scope_url: str = "http://127.0.0.1:8003",
    datasets_dir: Path = DATASETS_DIR,
    sample_emails_path: Path = SAMPLE_EMAILS_PATH,
    results_dir: Path = DEFAULT_RESULTS_DIR,
    proposal_store_dir: Path = DEFAULT_PROPOSAL_STORE_DIR,
    limit: int | None = None,
    case_ids: list[str] | None = None,
    top_k: int = 5,
    delay_seconds: float = 0.0,
    adapter: Any | None = None,
) -> tuple[dict[str, Any], Path]:
    """Execute one or all evaluation tasks and persist timestamped JSON results."""
    resolved_provider = provider or (
        "mock" if mode == "mock" else os.getenv("LLM_PROVIDER", "gemini")
    )
    resolved_model = model or (
        "mock-offline"
        if mode == "mock"
        else os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    )

    if mode == "http" and resolved_provider == "claude" and not os.getenv("ANTHROPIC_API_KEY"):
        raise RuntimeError(
            "ANTHROPIC_API_KEY is missing in environment; cannot execute real Claude model evaluation."
        )

    owns_adapter = adapter is None
    if adapter is None:
        if mode == "mock":
            adapter = MockOfflineAdapter()
        else:
            adapter = LiveServiceAdapter(
                kb_url=kb_url,
                inbox_url=inbox_url,
                scope_url=scope_url,
                proposal_store_dir=proposal_store_dir,
            )

    selected_tasks = ["kb", "inbox", "scope"] if task == "all" else [task]
    task_summaries: dict[str, Any] = {}
    task_details: dict[str, list[dict[str, Any]]] = {}

    try:
        if "kb" in selected_tasks:
            kb_data = load_eval_dataset(datasets_dir / "knowledge_brain_eval.json")
            kb_cases = kb_data["cases"]
            if case_ids:
                allowed = set(case_ids)
                kb_cases = [c for c in kb_cases if c["id"] in allowed]
            if limit:
                kb_cases = kb_cases[:limit]
            kb_results = _execute_cases(
                kb_cases,
                task_label="kb",
                executor=lambda c: adapter.run_kb_case(c, k=top_k),
                evaluator=lambda c, p: evaluate_knowledge_brain_case(
                    c,
                    search_response=p["search"],
                    ask_response=p["ask"],
                    k=top_k,
                ),
                provider=resolved_provider,
                model=resolved_model,
                verbose=(mode != "mock"),
                delay_seconds=delay_seconds,
            )
            task_details["knowledge_brain"] = kb_results
            task_summaries["knowledge_brain"] = aggregate_task_results(kb_results)

        if "inbox" in selected_tasks:
            inbox_cases = load_inbox_cases_with_emails(
                datasets_dir / "inbox_agent_eval.json",
                sample_emails_path,
            )
            if case_ids:
                allowed = set(case_ids)
                inbox_cases = [c for c in inbox_cases if c["id"] in allowed]
            if limit:
                inbox_cases = inbox_cases[:limit]
            inbox_results = _execute_cases(
                inbox_cases,
                task_label="inbox",
                executor=lambda c: adapter.run_inbox_case(c),
                evaluator=lambda c, p: evaluate_inbox_agent_case(c, process_response=p),
                provider=resolved_provider,
                model=resolved_model,
                verbose=(mode != "mock"),
                delay_seconds=delay_seconds,
            )
            task_details["inbox_agent"] = inbox_results
            task_summaries["inbox_agent"] = aggregate_task_results(inbox_results)

        if "scope" in selected_tasks:
            scope_data = load_eval_dataset(datasets_dir / "meeting_to_scope_eval.json")
            adapter.ensure_scope_baseline(scope_data.get("baseline_proposal_for_followups"))
            scope_cases = scope_data["cases"]
            if case_ids:
                allowed = set(case_ids)
                scope_cases = [c for c in scope_cases if c["id"] in allowed]
            if limit:
                scope_cases = scope_cases[:limit]
            scope_results = _execute_cases(
                scope_cases,
                task_label="scope",
                executor=lambda c: adapter.run_scope_case(c),
                evaluator=lambda c, p: evaluate_meeting_to_scope_case(c, api_response=p),
                provider=resolved_provider,
                model=resolved_model,
                verbose=(mode != "mock"),
                delay_seconds=delay_seconds,
            )
            task_details["meeting_to_scope"] = scope_results
            task_summaries["meeting_to_scope"] = aggregate_task_results(scope_results)
    finally:
        if owns_adapter and hasattr(adapter, "close"):
            adapter.close()

    now = datetime.now(timezone.utc)
    timestamp_slug = now.strftime("%Y%m%dT%H%M%SZ")
    safe_model = resolved_model.replace("/", "_").replace(":", "_")
    run_id = f"eval_{task}_{resolved_provider}_{safe_model}_{timestamp_slug}"

    report = {
        "run_id": run_id,
        "generated_at": now.isoformat(),
        "execution_mode": "mock_offline" if mode == "mock" else "live_http",
        "provider": resolved_provider,
        "model": resolved_model,
        "task_filter": task,
        "claude_access_available": bool(os.getenv("ANTHROPIC_API_KEY")),
        "tasks": task_summaries,
        "cases": task_details,
    }

    results_dir.mkdir(parents=True, exist_ok=True)
    output_path = results_dir / f"{run_id}.json"
    output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report, output_path


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="AI Tech Consultant Evaluation Runner")
    parser.add_argument("--task", choices=["kb", "inbox", "scope", "all"], default="all")
    parser.add_argument("--mode", choices=["http", "mock"], default="http")
    parser.add_argument("--provider", default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--kb-url", default="http://127.0.0.1:8001")
    parser.add_argument("--inbox-url", default="http://127.0.0.1:8002")
    parser.add_argument("--scope-url", default="http://127.0.0.1:8003")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--case-ids", default=None, help="Comma-separated subset of case IDs to execute")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--delay-seconds", type=float, default=0.0)
    parser.add_argument("--compare", nargs=2, metavar=("RUN_A", "RUN_B"), default=None)
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    if args.compare:
        run_a = json.loads(Path(args.compare[0]).read_text(encoding="utf-8"))
        run_b = json.loads(Path(args.compare[1]).read_text(encoding="utf-8"))
        print(json.dumps(compare_model_runs(run_a, run_b), indent=2))
        return

    parsed_case_ids = (
        [c.strip() for c in args.case_ids.split(",") if c.strip()]
        if args.case_ids
        else None
    )
    report, output_path = run_evaluation_suite(
        task=args.task,
        mode=args.mode,
        provider=args.provider,
        model=args.model,
        kb_url=args.kb_url,
        inbox_url=args.inbox_url,
        scope_url=args.scope_url,
        limit=args.limit,
        case_ids=parsed_case_ids,
        top_k=args.top_k,
        delay_seconds=args.delay_seconds,
    )
    print(f"Saved evaluation results to: {output_path}")
    print(json.dumps({"run_id": report["run_id"], "tasks": report["tasks"]}, indent=2))


if __name__ == "__main__":
    main()
