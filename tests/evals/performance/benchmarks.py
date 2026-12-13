"""Latency statistics, honest token/cost tracking, and model comparison aggregation."""

from collections.abc import Sequence
import math
from typing import Any


def _mean_non_null(values: Sequence[float | int | None]) -> float | None:
    clean = [float(v) for v in values if v is not None]
    if not clean:
        return None
    return round(sum(clean) / float(len(clean)), 4)


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 2)
    rank = (len(sorted_vals) - 1) * pct
    lower = math.floor(rank)
    upper = math.ceil(rank)
    if lower == upper:
        return round(sorted_vals[int(rank)], 2)
    weight = rank - lower
    val = sorted_vals[lower] * (1.0 - weight) + sorted_vals[upper] * weight
    return round(val, 2)


def summarize_latencies(latencies_ms: Sequence[float]) -> dict[str, float | int | None]:
    """Compute count, min, mean, p50, p95, and max latency in milliseconds."""
    clean = sorted(float(x) for x in latencies_ms if x is not None and x >= 0.0)
    if not clean:
        return {
            "count": 0,
            "min_ms": None,
            "mean_ms": None,
            "p50_ms": None,
            "p95_ms": None,
            "max_ms": None,
        }
    return {
        "count": len(clean),
        "min_ms": round(clean[0], 2),
        "mean_ms": round(sum(clean) / float(len(clean)), 2),
        "p50_ms": _percentile(clean, 0.50),
        "p95_ms": _percentile(clean, 0.95),
        "max_ms": round(clean[-1], 2),
    }


def extract_usage_and_cost(
    payload: dict[str, Any] | None,
    *,
    provider: str | None = None,
    model: str | None = None,
    pricing_per_million_tokens: dict[str, tuple[float, float]] | None = None,
) -> dict[str, Any]:
    """Extract token usage & cost only when reliably exposed; never fabricate estimates."""
    usage = (payload or {}).get("usage") if isinstance(payload, dict) else None
    if not isinstance(usage, dict):
        return {
            "prompt_tokens": None,
            "completion_tokens": None,
            "total_tokens": None,
            "estimated_cost_usd": None,
            "availability": "unavailable",
        }

    prompt_tok = usage.get("prompt_tokens")
    comp_tok = usage.get("completion_tokens")
    total_tok = usage.get("total_tokens")
    if prompt_tok is None and comp_tok is None and total_tok is None:
        return {
            "prompt_tokens": None,
            "completion_tokens": None,
            "total_tokens": None,
            "estimated_cost_usd": None,
            "availability": "unavailable",
        }

    cost_usd: float | None = None
    pricing = (pricing_per_million_tokens or {}).get(f"{provider}:{model}")
    if pricing and prompt_tok is not None and comp_tok is not None:
        in_rate, out_rate = pricing
        cost_usd = round((prompt_tok / 1_000_000.0) * in_rate + (comp_tok / 1_000_000.0) * out_rate, 6)

    return {
        "prompt_tokens": prompt_tok,
        "completion_tokens": comp_tok,
        "total_tokens": total_tok if total_tok is not None else ((prompt_tok or 0) + (comp_tok or 0)),
        "estimated_cost_usd": cost_usd,
        "availability": "available" if cost_usd is not None else "tokens_only",
    }


def aggregate_task_results(case_results: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Compute per-task summary metrics, pass rate, latency stats, and honest token/cost sums."""
    total = len(case_results)
    succeeded = sum(1 for r in case_results if r.get("success") is True)
    passed = sum(
        1 for r in case_results if r.get("success") is True and (r.get("scores") or {}).get("passed") is True
    )
    latencies = [float(r["latency_ms"]) for r in case_results if r.get("latency_ms") is not None]

    metric_keys: set[str] = set()
    for r in case_results:
        if r.get("success") is True and isinstance(r.get("scores"), dict):
            for k, v in r["scores"].items():
                if k not in {"passed", "is_prompt_injection"} and isinstance(v, (int, float)):
                    metric_keys.add(k)

    metrics: dict[str, float | None] = {}
    for key in sorted(metric_keys):
        metrics[key] = _mean_non_null(
            [
                (r.get("scores") or {}).get(key)
                for r in case_results
                if r.get("success") is True
            ]
        )

    prompt_tokens_list = [
        (r.get("token_usage") or {}).get("prompt_tokens")
        for r in case_results
        if (r.get("token_usage") or {}).get("prompt_tokens") is not None
    ]
    comp_tokens_list = [
        (r.get("token_usage") or {}).get("completion_tokens")
        for r in case_results
        if (r.get("token_usage") or {}).get("completion_tokens") is not None
    ]
    costs_list = [
        (r.get("token_usage") or {}).get("estimated_cost_usd")
        for r in case_results
        if (r.get("token_usage") or {}).get("estimated_cost_usd") is not None
    ]

    return {
        "total_cases": total,
        "executed_successfully": succeeded,
        "failed_cases": total - succeeded,
        "passed_cases": passed,
        "pass_rate": round(passed / float(total), 4) if total else 0.0,
        "metrics": metrics,
        "latency": summarize_latencies(latencies),
        "token_usage": {
            "prompt_tokens": sum(prompt_tokens_list) if prompt_tokens_list else None,
            "completion_tokens": sum(comp_tokens_list) if comp_tokens_list else None,
            "total_tokens": (
                sum(prompt_tokens_list) + sum(comp_tokens_list)
                if prompt_tokens_list and comp_tokens_list
                else None
            ),
            "estimated_cost_usd": round(sum(costs_list), 6) if costs_list else None,
        },
    }


def compare_model_runs(
    run_a: dict[str, Any],
    run_b: dict[str, Any],
) -> dict[str, Any]:
    """Compare two saved evaluation runs side-by-side by task, quality, latency, and cost."""
    tasks_a = run_a.get("tasks") or {}
    tasks_b = run_b.get("tasks") or {}
    all_tasks = sorted(set(tasks_a.keys()) | set(tasks_b.keys()))

    comparisons: dict[str, Any] = {}
    for task in all_tasks:
        sum_a = tasks_a.get(task) or {}
        sum_b = tasks_b.get(task) or {}
        metrics_a = sum_a.get("metrics") or {}
        metrics_b = sum_b.get("metrics") or {}
        metric_deltas: dict[str, dict[str, float | None]] = {}
        for m_key in sorted(set(metrics_a.keys()) | set(metrics_b.keys())):
            va = metrics_a.get(m_key)
            vb = metrics_b.get(m_key)
            delta = round(float(vb) - float(va), 4) if (va is not None and vb is not None) else None
            metric_deltas[m_key] = {
                "model_a": va,
                "model_b": vb,
                "delta_b_minus_a": delta,
            }

        lat_a = (sum_a.get("latency") or {}).get("p50_ms")
        lat_b = (sum_b.get("latency") or {}).get("p50_ms")
        cost_a = (sum_a.get("token_usage") or {}).get("estimated_cost_usd")
        cost_b = (sum_b.get("token_usage") or {}).get("estimated_cost_usd")

        comparisons[task] = {
            "pass_rate": {
                "model_a": sum_a.get("pass_rate"),
                "model_b": sum_b.get("pass_rate"),
            },
            "metrics": metric_deltas,
            "p50_latency_ms": {
                "model_a": lat_a,
                "model_b": lat_b,
                "delta_b_minus_a": round(float(lat_b) - float(lat_a), 2)
                if (lat_a is not None and lat_b is not None)
                else None,
            },
            "estimated_cost_usd": {
                "model_a": cost_a,
                "model_b": cost_b,
            },
        }

    return {
        "model_a": {
            "provider": run_a.get("provider"),
            "model": run_a.get("model"),
            "execution_mode": run_a.get("execution_mode"),
            "run_id": run_a.get("run_id"),
        },
        "model_b": {
            "provider": run_b.get("provider"),
            "model": run_b.get("model"),
            "execution_mode": run_b.get("execution_mode"),
            "run_id": run_b.get("run_id"),
        },
        "tasks": comparisons,
    }
