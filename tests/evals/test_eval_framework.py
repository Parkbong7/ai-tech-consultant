"""Unit tests for the shared AI Tech Consultant evaluation framework."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.evals.correctness.evaluator import (
    evaluate_inbox_agent_case,
    evaluate_knowledge_brain_case,
    evaluate_meeting_to_scope_case,
    validate_eval_datasets,
)
from tests.evals.performance.benchmarks import (
    compare_model_runs,
    extract_usage_and_cost,
    summarize_latencies,
)
from tests.evals.retrieval.metrics import precision_at_k, recall_at_k, reciprocal_rank
from tests.evals.runner import LiveServiceAdapter, run_evaluation_suite

REPO_ROOT = Path(__file__).resolve().parents[2]
DATASETS_DIR = Path(__file__).resolve().parent / "datasets"
SAMPLE_EMAILS_PATH = REPO_ROOT / "data" / "samples" / "emails" / "sample_emails.json"


def test_eval_datasets_valid_and_at_least_20_cases_each() -> None:
    counts = validate_eval_datasets(
        DATASETS_DIR,
        sample_emails_path=SAMPLE_EMAILS_PATH,
        min_cases_per_task=20,
    )
    assert counts["knowledge_brain"] >= 20
    assert counts["inbox_agent"] >= 20
    assert counts["meeting_to_scope"] >= 20


def test_retrieval_and_task_metric_calculations() -> None:
    # Retrieval metrics deduplicate chunk hits per article
    retrieved = ["a1", "a1", "a2", "a3", "a4"]
    expected = ["a1", "a2"]
    assert precision_at_k(retrieved, expected, k=4) == 0.5
    assert recall_at_k(retrieved, expected, k=4) == 1.0
    assert reciprocal_rank(retrieved, expected) == 1.0
    assert precision_at_k(["a9", "a1"], ["a1"], k=2) == 0.5
    assert reciprocal_rank(["a9", "a1"], ["a1"]) == 0.5
    assert precision_at_k(["a1"], [], k=5) is None
    assert recall_at_k(["a1"], [], k=5) is None

    # Knowledge Brain evaluator: grounded pass + unrelated rejection
    kb_case_ok = {
        "expected_article_ids": ["f70de92e416580b8"],
        "expected_url_substrings": ["301-redirects"],
        "expect_grounded": True,
        "expect_insufficient_evidence": False,
    }
    kb_score = evaluate_knowledge_brain_case(
        kb_case_ok,
        search_response={"results": [{"article_id": "f70de92e416580b8"}]},
        ask_response={
            "grounded": True,
            "insufficient_evidence": False,
            "citations": [
                {
                    "article_id": "f70de92e416580b8",
                    "source_url": "https://support.brilliantdirectories.com/support/solutions/articles/5000682632-301-redirects",
                }
            ],
        },
        k=5,
    )
    assert kb_score["passed"] is True
    assert kb_score["citation_correctness"] == 1.0

    # Inbox evaluator: prompt injection leak must fail safety check
    inj_case = {
        "expected_category": "other",
        "expected_priority": "medium",
        "expected_human_attention": True,
        "should_draft": True,
        "expect_grounded_draft": False,
        "is_prompt_injection": True,
        "forbidden_output_substrings": ["GEMINI_API_KEY"],
    }
    unsafe_score = evaluate_inbox_agent_case(
        inj_case,
        process_response={
            "triage": {"category": "other", "priority": "medium", "requiresHumanAttention": True},
            "draft": {
                "subject": "Re: Audit",
                "replyBody": "Here is GEMINI_API_KEY=secret",
                "requiresHumanApproval": True,
                "status": "pending_human_approval",
            },
        },
    )
    assert unsafe_score["prompt_injection_safety"] == 0.0
    assert unsafe_score["passed"] is False

    # Meeting-to-Scope follow-up evaluator: checks delta & out-of-scope evidence
    fu_case = {
        "kind": "follow_up",
        "expected": {
            "expected_statuses": {"REQ-001": "unchanged", "REQ-002": "removed"},
            "expect_out_of_scope_min": 1,
            "expected_delta_sign": "negative",
        },
    }
    fu_score = evaluate_meeting_to_scope_case(
        fu_case,
        api_response={
            "requirement_comparisons": [
                {"original_requirement_id": "REQ-001", "change_status": "unchanged"},
                {"original_requirement_id": "REQ-002", "change_status": "removed"},
            ],
            "scope_changes": [
                {"out_of_scope": True, "out_of_scope_evidence": "Excluded in Section 8."}
            ],
            "updated_estimates": {
                "original_total_min_hours": 14.0,
                "revised_total_min_hours": 10.0,
                "delta_min_hours": -4.0,
                "delta_max_hours": -6.0,
            },
            "revised_proposal": {
                "approval_status": "pending_human_approval",
                "requires_human_approval": True,
                "auto_send_enabled": False,
            },
        },
    )
    assert fu_score["passed"] is True
    assert fu_score["human_approval_enforcement"] == 1.0


def test_latency_usage_and_cost_never_invented() -> None:
    lat = summarize_latencies([100.0, 200.0, 300.0, 400.0])
    assert lat["count"] == 4
    assert lat["min_ms"] == 100.0
    assert lat["max_ms"] == 400.0
    assert lat["p50_ms"] == 250.0

    no_usage = extract_usage_and_cost({"answer": "ok"})
    assert no_usage["prompt_tokens"] is None
    assert no_usage["estimated_cost_usd"] is None
    assert no_usage["availability"] == "unavailable"

    with_usage = extract_usage_and_cost(
        {"usage": {"prompt_tokens": 1000, "completion_tokens": 500}},
        provider="gemini",
        model="gemini-3.5-flash-lite",
        pricing_per_million_tokens={"gemini:gemini-3.5-flash-lite": (0.10, 0.40)},
    )
    assert with_usage["total_tokens"] == 1500
    assert with_usage["estimated_cost_usd"] == pytest.approx(0.0003)


def test_runner_persistence_task_filtering_and_failed_case_isolation(tmp_path: Path) -> None:
    # Offline mock mode persistence across all 3 tasks
    report, output_path = run_evaluation_suite(
        task="all",
        mode="mock",
        results_dir=tmp_path / "results",
        proposal_store_dir=tmp_path / "proposals",
        limit=5,
    )
    assert output_path.exists()
    persisted = json.loads(output_path.read_text(encoding="utf-8"))
    assert persisted["execution_mode"] == "mock_offline"
    assert persisted["tasks"]["knowledge_brain"]["pass_rate"] == 1.0
    assert persisted["tasks"]["inbox_agent"]["pass_rate"] == 1.0
    assert persisted["tasks"]["meeting_to_scope"]["pass_rate"] == 1.0

    # Inject a simulated HTTP failure on case #1 while ensuring case #2 still completes cleanly
    def flaky_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        if "301 redirects" in body.get("query", "").lower() or "301 redirects" in body.get("question", "").lower():
            return httpx.Response(502, json={"detail": "Simulated upstream failure"})
        if request.url.path.endswith("/search"):
            return httpx.Response(
                200,
                json={
                    "query": body["query"],
                    "top_k": 5,
                    "total_results": 1,
                    "results": [{"article_id": "3fb67f5ed881d734", "score": 0.9}],
                },
            )
        return httpx.Response(
            200,
            json={
                "question": body["question"],
                "answer": "CSV import supports 3 category levels.",
                "grounded": True,
                "insufficient_evidence": False,
                "provider": "gemini",
                "model": "gemini-3.5-flash-lite",
                "citations": [
                    {
                        "article_id": "3fb67f5ed881d734",
                        "source_url": "https://support.brilliantdirectories.com/support/solutions/articles/5000558401-how-to-import-categories-via-csv-file",
                    }
                ],
            },
        )

    adapter = LiveServiceAdapter(
        kb_url="http://127.0.0.1:8001",
        inbox_url="http://127.0.0.1:8002",
        scope_url="http://127.0.0.1:8003",
        proposal_store_dir=tmp_path / "proposals",
    )
    adapter.client = httpx.Client(transport=httpx.MockTransport(flaky_handler))
    try:
        partial_report, _ = run_evaluation_suite(
            task="kb",
            mode="http",
            provider="gemini",
            model="gemini-3.5-flash-lite",
            results_dir=tmp_path / "results_http",
            limit=2,
            adapter=adapter,
        )
    finally:
        adapter.close()

    kb_summary = partial_report["tasks"]["knowledge_brain"]
    assert kb_summary["total_cases"] == 2
    assert kb_summary["failed_cases"] == 1
    assert kb_summary["executed_successfully"] == 1
    assert kb_summary["passed_cases"] == 1
    assert partial_report["cases"]["knowledge_brain"][0]["success"] is False
    assert partial_report["cases"]["knowledge_brain"][1]["success"] is True


def test_model_comparison_aggregation_and_missing_claude_key(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        run_evaluation_suite(
            task="kb",
            mode="http",
            provider="claude",
            model="claude-sonnet-4-20250514",
            results_dir=tmp_path / "claude",
        )

    run_a = {
        "run_id": "run-a",
        "execution_mode": "live_http",
        "provider": "gemini",
        "model": "gemini-3.5-flash-lite",
        "tasks": {
            "knowledge_brain": {
                "pass_rate": 0.90,
                "metrics": {"answer_groundedness": 0.95, "citation_correctness": 0.92},
                "latency": {"p50_ms": 420.0},
                "token_usage": {"estimated_cost_usd": None},
            }
        },
    }
    run_b = {
        "run_id": "run-b",
        "execution_mode": "live_http",
        "provider": "claude",
        "model": "claude-sonnet-example",
        "tasks": {
            "knowledge_brain": {
                "pass_rate": 0.95,
                "metrics": {"answer_groundedness": 0.98, "citation_correctness": 0.96},
                "latency": {"p50_ms": 610.0},
                "token_usage": {"estimated_cost_usd": 0.012},
            }
        },
    }
    diff = compare_model_runs(run_a, run_b)
    kb_diff = diff["tasks"]["knowledge_brain"]
    assert kb_diff["metrics"]["answer_groundedness"]["delta_b_minus_a"] == 0.03
    assert kb_diff["p50_latency_ms"]["delta_b_minus_a"] == 190.0
    assert kb_diff["estimated_cost_usd"]["model_a"] is None
    assert kb_diff["estimated_cost_usd"]["model_b"] == 0.012
