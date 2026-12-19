#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUNTIME="$ROOT/.runtime"
mkdir -p "$RUNTIME"
cd "$ROOT"

is_visionquest_process() {
  local kind="$1" pid="$2" command_line
  command_line="$(ps -p "$pid" -o args= 2>/dev/null || true)"
  if [[ "$kind" == backend ]]; then
    [[ "$command_line" == *"$ROOT/.venv/bin/python"* && "$command_line" == *"uvicorn backend.main:app"* ]]
  else
    [[ "$command_line" == *"$ROOT/frontend/node_modules/.bin/vite"* ]]
  fi
}

if [[ ! -x "$ROOT/.venv/bin/python" || ! -x "$ROOT/frontend/node_modules/.bin/vite" ]]; then
  echo "Dependencies are missing. Run scripts/install-backend.sh and scripts/install-frontend.sh first." >&2
  exit 1
fi
if ! command -v curl >/dev/null 2>&1; then
  echo "curl is required by the launch readiness check." >&2
  exit 1
fi
if [[ -f "$RUNTIME/backend.pid" ]] && kill -0 "$(cat "$RUNTIME/backend.pid")" 2>/dev/null && is_visionquest_process backend "$(cat "$RUNTIME/backend.pid")"; then
  echo "VISIONQUEST backend is already running (PID $(cat "$RUNTIME/backend.pid"))."
else
  rm -f "$RUNTIME/backend.pid"
  nohup "$ROOT/.venv/bin/python" -m uvicorn backend.main:app --host 127.0.0.1 --port 8001 --no-access-log >"$RUNTIME/backend.log" 2>&1 </dev/null &
  echo "$!" > "$RUNTIME/backend.pid"
fi
if [[ -f "$RUNTIME/frontend.pid" ]] && kill -0 "$(cat "$RUNTIME/frontend.pid")" 2>/dev/null && is_visionquest_process frontend "$(cat "$RUNTIME/frontend.pid")"; then
  echo "VISIONQUEST interface is already running (PID $(cat "$RUNTIME/frontend.pid"))."
else
  rm -f "$RUNTIME/frontend.pid"
  cd "$ROOT/frontend"
  nohup "$ROOT/frontend/node_modules/.bin/vite" --host 127.0.0.1 --port 5174 >"$RUNTIME/frontend.log" 2>&1 </dev/null &
  echo "$!" > "$RUNTIME/frontend.pid"
fi

for _ in {1..30}; do
  if curl --silent --fail http://127.0.0.1:8001/api/health >/dev/null && curl --silent --fail http://127.0.0.1:5174/ >/dev/null; then
    echo "VISIONQUEST V2 is ready: http://127.0.0.1:5174"
    echo "Logs: $RUNTIME/backend.log and $RUNTIME/frontend.log"
    exit 0
  fi
  sleep 1
done
echo "VISIONQUEST did not become ready. See $RUNTIME/backend.log and $RUNTIME/frontend.log." >&2
exit 1
