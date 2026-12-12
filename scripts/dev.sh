#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PIDS=()

cleanup() {
  for pid in "${PIDS[@]:-}"; do
    kill "$pid" 2>/dev/null || true
  done
}
trap cleanup EXIT INT TERM

(cd "$ROOT_DIR/knowledge-brain" && uvicorn app.main:app --host 0.0.0.0 --port "${KNOWLEDGE_BRAIN_PORT:-8001}" --reload) &
PIDS+=($!)

(cd "$ROOT_DIR/meeting-to-scope" && uvicorn app.main:app --host 0.0.0.0 --port "${MEETING_TO_SCOPE_PORT:-8003}" --reload) &
PIDS+=($!)

if [ -d "$ROOT_DIR/inbox-agent/node_modules" ]; then
  (cd "$ROOT_DIR/inbox-agent" && npm run dev) &
  PIDS+=($!)
fi

if [ -d "$ROOT_DIR/frontend/node_modules" ]; then
  (cd "$ROOT_DIR/frontend" && npm run dev) &
  PIDS+=($!)
fi

wait
