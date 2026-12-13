"""Idempotent daily sitemap synchronization CLI for Knowledge Brain.

Supports two execution modes:
1. Live HTTP trigger against a running Knowledge Brain API:
   `python scripts/daily_sitemap_sync.py --api-url http://127.0.0.1:8001`
2. Standalone offline/direct execution (no running web server required, e.g. CI or Task Scheduler):
   `python scripts/daily_sitemap_sync.py --direct --sitemap-url https://support.brilliantdirectories.com/support/sitemap.xml`
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
from pathlib import Path
import sys
import urllib.request

REPO_ROOT = Path(__file__).resolve().parents[1]
logger = logging.getLogger("daily_sitemap_sync")


def run_via_api(
    *,
    api_url: str,
    sitemap_source: str | None,
    batch_size: int,
    max_articles: int | None,
    timeout_seconds: float,
) -> dict:
    payload: dict[str, object] = {"batch_size": batch_size}
    if sitemap_source:
        payload["sitemap_source"] = sitemap_source
    if max_articles is not None:
        payload["max_articles"] = max_articles

    req = urllib.request.Request(
        f"{api_url.rstrip('/')}/api/v1/ingestion/sync",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
        return json.loads(resp.read().decode("utf-8"))


async def run_direct(
    *,
    sitemap_source: str | None,
    batch_size: int,
    max_articles: int | None,
    data_dir: Path | None = None,
    resume_run_id: str | None = None,
) -> dict:
    kb_root = REPO_ROOT / "knowledge-brain"
    if str(kb_root) not in sys.path:
        sys.path.insert(0, str(kb_root))

    from app.core.config import Settings, settings
    from app.ingestion.sync_pipeline import IngestionPipeline

    app_settings = Settings(data_dir=data_dir.resolve()) if data_dir is not None else settings
    effective_source = sitemap_source or app_settings.default_sitemap_url
    pipeline = IngestionPipeline(app_settings)
    result = await pipeline.run(
        sitemap_source=effective_source,
        max_articles=max_articles,
        batch_size=batch_size,
        resume_run_id=resume_run_id,
    )
    return result.model_dump(mode="json")


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO"),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    parser = argparse.ArgumentParser(description="Idempotent daily Knowledge Brain sitemap sync")
    parser.add_argument("--direct", action="store_true", help="Run IngestionPipeline directly without HTTP API")
    parser.add_argument("--api-url", default="http://127.0.0.1:8001", help="Running Knowledge Brain API URL")
    parser.add_argument(
        "--sitemap-url",
        default=None,
        help="Optional sitemap XML URL or local path (defaults to configured live sitemap when --direct)",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="Optional isolated data directory (useful for safe test runs)",
    )
    parser.add_argument("--batch-size", type=int, default=25)
    parser.add_argument("--max-articles", type=int, default=None)
    parser.add_argument("--resume-run-id", default=None)
    parser.add_argument("--timeout-seconds", type=float, default=300.0)
    args = parser.parse_args(argv)

    if args.direct:
        logger.info("Starting direct sitemap sync (source=%s)", args.sitemap_url or "default_sitemap_url")
        result = asyncio.run(
            run_direct(
                sitemap_source=args.sitemap_url,
                batch_size=args.batch_size,
                max_articles=args.max_articles,
                data_dir=args.data_dir,
                resume_run_id=args.resume_run_id,
            )
        )
    else:
        logger.info("Triggering Knowledge Brain sync API at %s", args.api_url)
        result = run_via_api(
            api_url=args.api_url,
            sitemap_source=args.sitemap_url,
            batch_size=args.batch_size,
            max_articles=args.max_articles,
            timeout_seconds=args.timeout_seconds,
        )

    summary = {
        "run_id": result.get("run_id"),
        "status": result.get("status"),
        "sitemap_version": result.get("sitemap_version"),
        "sitemap_changed": result.get("sitemap_changed"),
        "total_discovered": result.get("total_discovered"),
        "new_count": len(result.get("new_articles", [])),
        "updated_count": len(result.get("updated_articles", [])),
        "unchanged_count": len(result.get("unchanged_articles", [])),
        "deleted_count": len(result.get("deleted_articles", [])),
        "failed_count": len(result.get("failed_urls", {})),
    }
    logger.info("Sync completed: %s", json.dumps(summary))
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
