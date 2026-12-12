"""Unit tests for the cross-platform startup orchestrator in scripts/start.py."""

import http.server
from pathlib import Path
import socket
import sys
import threading

import pytest

from scripts import start


def test_parse_dotenv_and_build_central_env_preserves_data_dirs(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text(
        'LLM_PROVIDER=gemini\nGEMINI_API_KEY="super-secret-value"\nKNOWLEDGE_BRAIN_PORT=8101\n',
        encoding="utf-8",
    )
    (tmp_path / "data" / "sync").mkdir(parents=True)

    env, ports = start.build_central_env(repo_root=tmp_path, base_env={"PATH": "x"})
    assert ports["knowledge_brain"] == 8101
    assert ports["inbox_agent"] == 8002
    assert ports["meeting_to_scope"] == 8003
    assert ports["frontend"] == 5173
    assert env["KNOWLEDGE_BRAIN_DATA_DIR"] == str(tmp_path / "data")
    assert env["MEETING_TO_SCOPE_PROPOSAL_DIR"] == str(tmp_path / "data" / "sync" / "meeting_proposals")
    assert env["INBOX_FEEDBACK_FILE"] == str(tmp_path / "data" / "sync" / "inbox_feedback.json")
    assert env["VITE_KNOWLEDGE_BRAIN_API_URL"] == "http://localhost:8101"


def test_validate_prerequisites_detects_missing_deps_and_busy_port(tmp_path: Path) -> None:
    (tmp_path / "inbox-agent").mkdir()
    (tmp_path / "frontend").mkdir()

    # Bind an ephemeral localhost port so preflight sees it in use
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        busy_port = srv.getsockname()[1]

        errors = start.validate_prerequisites(
            tmp_path,
            {
                "knowledge_brain": busy_port,
                "inbox_agent": busy_port + 1,
                "meeting_to_scope": busy_port + 2,
                "frontend": busy_port + 3,
            },
        )
        assert any("inbox-agent/node_modules" in e for e in errors)
        assert any("frontend/node_modules" in e for e in errors)
        assert any(f"Port {busy_port}" in e for e in errors)


def test_wait_for_service_health_fails_fast_on_crashed_process(tmp_path: Path) -> None:
    svc = start.ManagedService(
        name="failing-service",
        port=59999,
        health_url="http://127.0.0.1:59999/health",
        cmd=[sys.executable, "-c", "import sys; print('boom!'); sys.exit(2)"],
        cwd=tmp_path,
        log_path=tmp_path / "fail.log",
    )
    start.start_service(svc, {"PATH": ""})
    try:
        with pytest.raises(RuntimeError, match="exited prematurely with code 2"):
            start.wait_for_service_health(svc, timeout_seconds=5.0, poll_interval_seconds=0.1)
        assert "boom!" in (tmp_path / "fail.log").read_text(encoding="utf-8")
    finally:
        start.stop_services([svc])


def test_wait_for_service_health_succeeds_against_live_http_handler(tmp_path: Path) -> None:
    class _OkHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')

        def log_message(self, format: str, *args: object) -> None:
            return

    server = http.server.HTTPServer(("127.0.0.1", 0), _OkHandler)
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        svc = start.ManagedService(
            name="ok-service",
            port=port,
            health_url=f"http://127.0.0.1:{port}/health",
            cmd=[sys.executable, "-c", "import time; time.sleep(5)"],
            cwd=tmp_path,
            log_path=tmp_path / "ok.log",
        )
        start.wait_for_service_health(svc, timeout_seconds=3.0, poll_interval_seconds=0.1)
    finally:
        server.shutdown()
        server.server_close()
