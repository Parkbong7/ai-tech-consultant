import json
from pathlib import Path
import shutil
import subprocess
import sys

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_daily_sitemap_sync_cli_incremental_deletion_and_idempotency(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    shutil.copytree(REPO_ROOT / "data" / "samples", data_dir / "samples")
    sitemap_file = data_dir / "samples" / "sitemap.xml"

    def _run_sync(*extra_args: str) -> dict:
        proc = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "scripts" / "daily_sitemap_sync.py"),
                "--direct",
                "--data-dir",
                str(data_dir),
                "--sitemap-url",
                str(sitemap_file),
                *extra_args,
            ],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        return json.loads(proc.stdout)

    # 1. Initial sync discovers 5 sample articles
    first = _run_sync("--batch-size", "2")
    assert first["status"] == "completed"
    assert first["sitemap_version"] == 1
    assert first["sitemap_changed"] is True
    assert first["new_count"] == 5
    assert first["deleted_count"] == 0

    # 2. Repeat run is strictly idempotent
    second = _run_sync("--batch-size", "2")
    assert second["status"] == "completed"
    assert second["sitemap_version"] == 1
    assert second["sitemap_changed"] is False
    assert second["new_count"] == 0
    assert second["updated_count"] == 0
    assert second["unchanged_count"] == 5
    assert second["deleted_count"] == 0

    # 3. Modify 1 article and delete 1 URL -> detected & tombstoned cleanly
    article_1 = data_dir / "samples" / "articles" / "article-1-api-gateway.html"
    article_1.write_text("<html><body><h1>API Gateway Updated</h1></body></html>", encoding="utf-8")
    xml_text = sitemap_file.read_text(encoding="utf-8")
    removed_block = (
        "  <url>\n"
        "    <loc>articles/article-5-security-zero-trust.html</loc>\n"
        "    <lastmod>2026-12-05T16:20:00Z</lastmod>\n"
        "  </url>\n"
    )
    assert removed_block in xml_text
    sitemap_file.write_text(xml_text.replace(removed_block, ""), encoding="utf-8")

    third = _run_sync("--batch-size", "2")
    assert third["status"] == "completed"
    assert third["sitemap_version"] == 2
    assert third["sitemap_changed"] is True
    assert third["updated_count"] == 1
    assert third["unchanged_count"] == 3
    assert third["deleted_count"] == 1


def test_github_actions_daily_sync_workflow_yaml_is_valid() -> None:
    workflow_path = REPO_ROOT / ".github" / "workflows" / "daily-sitemap-sync.yml"
    assert workflow_path.exists()
    parsed = yaml.safe_load(workflow_path.read_text(encoding="utf-8"))
    assert isinstance(parsed, dict)
    # PyYAML parses top-level YAML `on:` as boolean True or "on"
    triggers = parsed.get("on") or parsed.get(True)
    assert isinstance(triggers, dict)
    assert "schedule" in triggers
    assert "jobs" in parsed and "daily-sync" in parsed["jobs"]
