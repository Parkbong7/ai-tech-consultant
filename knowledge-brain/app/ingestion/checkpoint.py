import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from app.schemas.ingestion import BatchCheckpoint


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class CheckpointStore:
    """Persists batch progress so interrupted or partially failed ingestion runs can resume."""

    def __init__(self, sync_dir: Path) -> None:
        self.checkpoints_dir = sync_dir / "checkpoints"

    def _path_for(self, run_id: str) -> Path:
        return self.checkpoints_dir / f"{run_id}.json"

    def create(
        self,
        *,
        sitemap_source: str,
        sitemap_version: int,
        batch_size: int,
        discovered_urls: list[str],
    ) -> BatchCheckpoint:
        now = _utc_now()
        checkpoint = BatchCheckpoint(
            run_id=uuid4().hex[:12],
            sitemap_source=sitemap_source,
            sitemap_version=sitemap_version,
            batch_size=batch_size,
            total_urls=len(discovered_urls),
            next_index=0,
            discovered_urls=discovered_urls,
            processed_urls=[],
            failed_urls={},
            status="running",
            created_at=now,
            updated_at=now,
        )
        self.save(checkpoint)
        return checkpoint

    def load(self, run_id: str) -> BatchCheckpoint:
        path = self._path_for(run_id)
        if not path.exists():
            raise FileNotFoundError(f"Checkpoint '{run_id}' not found.")
        return BatchCheckpoint.model_validate(json.loads(path.read_text(encoding="utf-8")))

    def save(self, checkpoint: BatchCheckpoint) -> None:
        self.checkpoints_dir.mkdir(parents=True, exist_ok=True)
        checkpoint.updated_at = _utc_now()
        self._path_for(checkpoint.run_id).write_text(
            checkpoint.model_dump_json(indent=2),
            encoding="utf-8",
        )
