#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUNTIME="$ROOT/.runtime"
stopped=0
for name in frontend backend; do
  pid_file="$RUNTIME/$name.pid"
  if [[ -f "$pid_file" ]]; then
    pid="$(cat "$pid_file")"
    if [[ "$pid" =~ ^[0-9]+$ ]] && kill -0 "$pid" 2>/dev/null; then
      command_line="$(ps -p "$pid" -o args= 2>/dev/null || true)"
      if { [[ "$name" == backend && "$command_line" == *"$ROOT/.venv/bin/python"* && "$command_line" == *"uvicorn backend.main:app"* ]]; } || { [[ "$name" == frontend && "$command_line" == *"$ROOT/frontend/node_modules/.bin/vite"* ]]; }; then
        kill "$pid" 2>/dev/null || true
        for _ in {1..30}; do
          kill -0 "$pid" 2>/dev/null || break
          sleep 0.2
        done
        if kill -0 "$pid" 2>/dev/null; then kill -9 "$pid" 2>/dev/null || true; fi
        echo "Stopped $name (PID $pid)."
        stopped=1
      else
        echo "Skipped stale $name PID $pid."
      fi
    fi
    rm -f "$pid_file"
  fi
done
if (( stopped == 0 )); then echo "VISIONQUEST was not running."; fi
