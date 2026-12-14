from pathlib import Path

from app.storage.proposal_store import ProposalStore


def test_seed_proposals_restores_follow_up_baseline_on_empty_store(tmp_path: Path) -> None:
    store_dir = tmp_path / "meeting_proposals"
    store = ProposalStore(store_dir)
    assert store.list_summaries() == []

    seeded = store.ensure_seed_proposals()
    assert seeded == 1
    summaries = store.list_summaries()
    assert len(summaries) == 1
    assert summaries[0].proposal_id == "PROP-EVAL-BASE-001"
    assert summaries[0].meeting_id == "mtg-eval-baseline"

    # Idempotent if already present.
    assert store.ensure_seed_proposals() == 0
