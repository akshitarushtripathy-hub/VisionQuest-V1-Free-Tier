#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
  echo "Node.js 22 or newer and npm are required. Install them with your preferred Node version manager." >&2
  exit 1
fi
NODE_MAJOR="$(node -p 'Number(process.versions.node.split(".")[0])')"
if (( NODE_MAJOR < 22 )); then
  echo "Found Node $(node --version); use Node.js 22 or newer." >&2
  exit 1
fi
cd "$ROOT/frontend"
npm install --no-audit --no-fund
echo "Frontend installed in $ROOT/frontend/node_modules"
