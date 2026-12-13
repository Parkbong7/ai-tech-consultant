"""Retrieval evaluation metrics (Precision@K, Recall@K, Mean Reciprocal Rank)."""

from collections.abc import Sequence


def _unique_preserve_order(items: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            ordered.append(item)
    return ordered


def precision_at_k(
    retrieved_article_ids: Sequence[str],
    expected_article_ids: Sequence[str],
    k: int = 5,
) -> float | None:
    """Compute unique-article Precision@K, or None when no ground-truth articles exist."""
    if not expected_article_ids or k <= 0:
        return None
    top_k = _unique_preserve_order(retrieved_article_ids)[:k]
    expected = set(expected_article_ids)
    hits = sum(1 for article_id in top_k if article_id in expected)
    return round(hits / float(k), 4)


def recall_at_k(
    retrieved_article_ids: Sequence[str],
    expected_article_ids: Sequence[str],
    k: int = 5,
) -> float | None:
    """Compute unique-article Recall@K, or None when no ground-truth articles exist."""
    expected = set(expected_article_ids)
    if not expected or k <= 0:
        return None
    top_k = set(_unique_preserve_order(retrieved_article_ids)[:k])
    return round(len(top_k & expected) / float(len(expected)), 4)


def reciprocal_rank(
    retrieved_article_ids: Sequence[str],
    expected_article_ids: Sequence[str],
) -> float | None:
    """Compute Reciprocal Rank for the highest-ranked expected article."""
    expected = set(expected_article_ids)
    if not expected:
        return None
    for rank, article_id in enumerate(_unique_preserve_order(retrieved_article_ids), start=1):
        if article_id in expected:
            return round(1.0 / float(rank), 4)
    return 0.0
