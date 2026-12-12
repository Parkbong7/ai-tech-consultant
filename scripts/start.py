"""Cross-platform one-command orchestrator for the AI Tech Consultant stack.

Startup order:
1. Validate prerequisites, central environment configuration, and port availability.
2. Start Knowledge Brain (:8001) and wait for GET /api/knowledge/health.
3. Start Inbox Agent (:8002) and Meeting-to-Scope (:8003) and wait for their /health endpoints.
4. Start React Frontend (:5173) only after all backends report healthy.
5. Supervise all processes and tear down cleanly on Ctrl+C, SIGTERM, or service crash.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time
from typing import TextIO
import urllib.error
import urllib.request

REPO_ROOT = Path(__file__).resolve().parents[1]
_SECRET_KEYS = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY", "HF_TOKEN")


@dataclass
class ManagedService:
    name: str
    port: int
    health_url: str
    cmd: list[str]
    cwd: Path
    log_path: Path
    process: subprocess.Popen[str] | None = None
    log_handle: TextIO | None = None


def parse_dotenv_file(env_path: Path) -> dict[str, str]:
    """Parse KEY=VALUE pairs from a .env file without mutating os.environ."""
    values: dict[str, str] = {}
    if not env_path.exists():
        return values
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, raw_val = line.split("=", 1)
        key = key.strip()
        val = raw_val.strip()
        if len(val) >= 2 and (
            (val.startswith('"') and val.endswith('"'))
            or (val.startswith("'") and val.endswith("'"))
        ):
            val = val[1:-1]
        if key:
            values[key] = val
    return values


def build_central_env(
    repo_root: Path = REPO_ROOT,
    base_env: dict[str, str] | None = None,
) -> tuple[dict[str, str], dict[str, int]]:
    """Build unified subprocess environment variables without logging secret values."""
    env = dict(base_env if base_env is not None else os.environ)
    dotenv_vals = parse_dotenv_file(repo_root / ".env")
    for k, v in dotenv_vals.items():
        env.setdefault(k, v)

    ports = {
        "knowledge_brain": int(env.get("KNOWLEDGE_BRAIN_PORT", "8001")),
        "inbox_agent": int(env.get("INBOX_AGENT_PORT", "8002")),
        "meeting_to_scope": int(env.get("MEETING_TO_SCOPE_PORT", "8003")),
        "frontend": int(env.get("FRONTEND_PORT", "5173")),
    }

    kb_url = f"http://127.0.0.1:{ports['knowledge_brain']}"
    env["KNOWLEDGE_BRAIN_PORT"] = str(ports["knowledge_brain"])
    env["INBOX_AGENT_PORT"] = str(ports["inbox_agent"])
    env["MEETING_TO_SCOPE_PORT"] = str(ports["meeting_to_scope"])
    env["FRONTEND_PORT"] = str(ports["frontend"])

    # Central service URLs preserving persistent root data paths.
    env["KNOWLEDGE_BRAIN_API_URL"] = env.get("KNOWLEDGE_BRAIN_API_URL") or kb_url
    env["KNOWLEDGE_BRAIN_DATA_DIR"] = str(repo_root / "data")
    env["MEETING_TO_SCOPE_PROPOSAL_DIR"] = str(repo_root / "data" / "sync" / "meeting_proposals")
    env["INBOX_FEEDBACK_FILE"] = str(repo_root / "data" / "sync" / "inbox_feedback.json")
    env["INBOX_SAMPLE_EMAILS_FILE"] = str(repo_root / "data" / "samples" / "emails" / "sample_emails.json")

    # Frontend Vite environment variables.
    env["VITE_KNOWLEDGE_BRAIN_API_URL"] = f"http://localhost:{ports['knowledge_brain']}"
    env["VITE_INBOX_AGENT_API_URL"] = f"http://localhost:{ports['inbox_agent']}"
    env["VITE_MEETING_TO_SCOPE_API_URL"] = f"http://localhost:{ports['meeting_to_scope']}"

    return env, ports


def is_port_in_use(host: str, port: int) -> bool:
    """Return True if a local TCP port is already accepting connections."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0


def check_http_health(url: str, timeout_seconds: float = 2.0) -> tuple[bool, str]:
    """Perform a simple HTTP GET health check without third-party HTTP deps."""
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            if 200 <= resp.status < 300:
                return True, f"HTTP {resp.status}"
            return False, f"HTTP {resp.status}"
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return False, str(exc)


def _tail_log(log_path: Path, max_lines: int = 25) -> str:
    if not log_path.exists():
        return "(no log output)"
    lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    return "\n".join(lines[-max_lines:]) if lines else "(empty log)"


def validate_prerequisites(repo_root: Path, ports: dict[str, int]) -> list[str]:
    """Check required binaries, installed node_modules, and free TCP ports."""
    errors: list[str] = []

    if shutil.which("node") is None:
        errors.append("Node.js ('node') was not found on PATH.")
    if shutil.which("npm") is None:
        errors.append("npm ('npm') was not found on PATH.")

    for pkg in ("inbox-agent", "frontend"):
        if not (repo_root / pkg / "node_modules").exists():
            errors.append(
                f"Missing dependencies in {pkg}/node_modules. Run: npm --prefix {pkg} install"
            )

    try:
        import uvicorn  # noqa: F401
    except ImportError:
        errors.append("Python package 'uvicorn' is not installed in the active environment.")

    for name, port in ports.items():
        if is_port_in_use("127.0.0.1", port):
            errors.append(f"Port {port} required by '{name}' is already in use.")

    return errors


def _ensure_inbox_built(repo_root: Path, env: dict[str, str]) -> None:
    dist_entry = repo_root / "inbox-agent" / "dist" / "index.js"
    if dist_entry.exists():
        return
    npm_cmd = shutil.which("npm") or "npm"
    print("[startup] Building inbox-agent TypeScript bundle (dist/index.js)...", flush=True)
    subprocess.run(
        [npm_cmd, "run", "build"],
        cwd=repo_root / "inbox-agent",
        env=env,
        check=True,
    )


def build_service_definitions(
    repo_root: Path,
    ports: dict[str, int],
) -> dict[str, ManagedService]:
    """Create service startup definitions with log paths under data/sync/logs/."""
    logs_dir = repo_root / "data" / "sync" / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    npm_cmd = shutil.which("npm") or "npm"
    node_cmd = shutil.which("node") or "node"

    return {
        "knowledge_brain": ManagedService(
            name="knowledge-brain",
            port=ports["knowledge_brain"],
            health_url=f"http://127.0.0.1:{ports['knowledge_brain']}/api/knowledge/health",
            cmd=[
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(ports["knowledge_brain"]),
            ],
            cwd=repo_root / "knowledge-brain",
            log_path=logs_dir / "knowledge-brain.log",
        ),
        "inbox_agent": ManagedService(
            name="inbox-agent",
            port=ports["inbox_agent"],
            health_url=f"http://127.0.0.1:{ports['inbox_agent']}/health",
            cmd=[node_cmd, "dist/index.js"],
            cwd=repo_root / "inbox-agent",
            log_path=logs_dir / "inbox-agent.log",
        ),
        "meeting_to_scope": ManagedService(
            name="meeting-to-scope",
            port=ports["meeting_to_scope"],
            health_url=f"http://127.0.0.1:{ports['meeting_to_scope']}/health",
            cmd=[
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(ports["meeting_to_scope"]),
            ],
            cwd=repo_root / "meeting-to-scope",
            log_path=logs_dir / "meeting-to-scope.log",
        ),
        "frontend": ManagedService(
            name="frontend",
            port=ports["frontend"],
            health_url=f"http://127.0.0.1:{ports['frontend']}/",
            cmd=[
                npm_cmd,
                "run",
                "dev",
                "--",
                "--host",
                "127.0.0.1",
                "--port",
                str(ports["frontend"]),
            ],
            cwd=repo_root / "frontend",
            log_path=logs_dir / "frontend.log",
        ),
    }


def start_service(service: ManagedService, env: dict[str, str]) -> None:
    """Launch a single service writing stdout/stderr cleanly to its log file."""
    service.log_handle = service.log_path.open("w", encoding="utf-8")
    service.process = subprocess.Popen(
        service.cmd,
        cwd=service.cwd,
        env=env,
        stdout=service.log_handle,
        stderr=subprocess.STDOUT,
        text=True,
    )


def wait_for_service_health(
    service: ManagedService,
    *,
    timeout_seconds: float = 45.0,
    poll_interval_seconds: float = 1.0,
) -> None:
    """Poll a service's health endpoint and fail fast if the process exits."""
    deadline = time.monotonic() + timeout_seconds
    last_reason = "not checked"

    while time.monotonic() < deadline:
        if service.process is not None:
            exit_code = service.process.poll()
            if exit_code is not None:
                tail = _tail_log(service.log_path)
                raise RuntimeError(
                    f"Service '{service.name}' exited prematurely with code {exit_code}.\nLogs ({service.log_path}):\n{tail}"
                )

        ok, detail = check_http_health(service.health_url)
        if ok:
            print(
                f"[ready] {service.name:<18} -> {service.health_url} ({detail})",
                flush=True,
            )
            return
        last_reason = detail
        time.sleep(poll_interval_seconds)

    tail = _tail_log(service.log_path)
    raise RuntimeError(
        f"Service '{service.name}' failed health check within {timeout_seconds:.0f}s ({last_reason}).\n"
        f"Logs ({service.log_path}):\n{tail}"
    )


def stop_services(services: list[ManagedService]) -> None:
    """Terminate all running child processes in reverse startup order."""
    for service in reversed(services):
        proc = service.process
        if proc is not None and proc.poll() is None:
            try:
                if sys.platform == "win32":
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        check=False,
                    )
                else:
                    proc.terminate()
                    proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass
        if service.log_handle is not None:
            try:
                service.log_handle.close()
            except Exception:  # noqa: BLE001
                pass
            service.log_handle = None


def run_stack(
    *,
    repo_root: Path = REPO_ROOT,
    timeout_seconds: float = 45.0,
    exit_after_ready: bool = False,
) -> int:
    """Start and supervise the entire AI Tech Consultant stack."""
    env, ports = build_central_env(repo_root)
    key_status = {k: bool(env.get(k)) for k in _SECRET_KEYS}
    print(
        f"[config] Provider={env.get('LLM_PROVIDER', 'gemini')} | Model={env.get('GEMINI_MODEL', 'gemini-3.5-flash-lite')} "
        f"| GEMINI_API_KEY set={key_status['GEMINI_API_KEY']} | ANTHROPIC_API_KEY set={key_status['ANTHROPIC_API_KEY']}",
        flush=True,
    )

    preflight_errors = validate_prerequisites(repo_root, ports)
    if preflight_errors:
        print("[error] Startup preflight checks failed:", file=sys.stderr)
        for err in preflight_errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    _ensure_inbox_built(repo_root, env)
    services_map = build_service_definitions(repo_root, ports)
    started: list[ManagedService] = []
    shutting_down = False

    def _handle_signal(_signum: int, _frame: object) -> None:
        nonlocal shutting_down
        shutting_down = True

    signal.signal(signal.SIGINT, _handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_signal)

    try:
        # 1. Start Knowledge Brain first (dependency for both Inbox Agent and Meeting-to-Scope).
        print("[startup] Starting Knowledge Brain...", flush=True)
        kb = services_map["knowledge_brain"]
        start_service(kb, env)
        started.append(kb)
        wait_for_service_health(kb, timeout_seconds=timeout_seconds)

        # 2. Start downstream backend services once Knowledge Brain is healthy.
        print("[startup] Starting Inbox Agent and Meeting-to-Scope...", flush=True)
        for key in ("inbox_agent", "meeting_to_scope"):
            svc = services_map[key]
            start_service(svc, env)
            started.append(svc)
        for key in ("inbox_agent", "meeting_to_scope"):
            wait_for_service_health(services_map[key], timeout_seconds=timeout_seconds)

        # 3. Start Frontend only after all three backends are healthy.
        print("[startup] All backends healthy. Starting React Frontend...", flush=True)
        fe = services_map["frontend"]
        start_service(fe, env)
        started.append(fe)
        wait_for_service_health(fe, timeout_seconds=timeout_seconds)

        print(
            f"\n[running] All 4 services are up!\n"
            f"  Dashboard UI     : http://localhost:{ports['frontend']}\n"
            f"  Knowledge Brain  : http://localhost:{ports['knowledge_brain']}/docs\n"
            f"  Inbox Agent      : http://localhost:{ports['inbox_agent']}/health\n"
            f"  Meeting-to-Scope : http://localhost:{ports['meeting_to_scope']}/docs\n"
            f"  Logs directory   : {repo_root / 'data' / 'sync' / 'logs'}\n"
            f"Press Ctrl+C to stop all services cleanly.\n",
            flush=True,
        )

        if exit_after_ready:
            return 0

        while not shutting_down:
            time.sleep(1.0)
            for svc in started:
                if svc.process is not None:
                    code = svc.process.poll()
                    if code is not None:
                        tail = _tail_log(svc.log_path)
                        print(
                            f"\n[fatal] Service '{svc.name}' stopped unexpectedly (exit code {code}). Shutting down stack...\n{tail}",
                            file=sys.stderr,
                            flush=True,
                        )
                        return 1
        return 0
    except KeyboardInterrupt:
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"\n[error] {exc}", file=sys.stderr, flush=True)
        return 1
    finally:
        print("[shutdown] Stopping all services...", flush=True)
        stop_services(started)
        print("[shutdown] All services stopped cleanly.", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Start the complete AI Tech Consultant stack.")
    parser.add_argument(
        "--timeout",
        type=float,
        default=45.0,
        help="Per-service startup health check timeout in seconds (default: 45).",
    )
    parser.add_argument(
        "--exit-after-ready",
        action="store_true",
        help="Verify startup and health of all 4 services, then shut down cleanly.",
    )
    args = parser.parse_args()
    raise SystemExit(
        run_stack(
            timeout_seconds=args.timeout,
            exit_after_ready=args.exit_after_ready,
        )
    )


if __name__ == "__main__":
    main()
