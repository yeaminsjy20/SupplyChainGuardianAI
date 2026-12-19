#!/usr/bin/env bash
# Start the local demo: FastAPI on 8000 and the Vite app on 5173.
# Run backend setup once before the hall demo:
#   uv venv --python 3.12 backend/.venv
#   uv pip install --python backend/.venv/bin/python -r backend/requirements.txt
#   npm ci
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

if [[ ! -x backend/.venv/bin/uvicorn ]]; then
  echo "Backend environment missing. Create backend/.venv with Python 3.12 first." >&2
  exit 1
fi

if [[ ! -d node_modules ]]; then
  echo "Frontend dependencies missing. Run npm ci first." >&2
  exit 1
fi

cleanup() {
  if [[ -n "${API_PID:-}" ]]; then kill "$API_PID" 2>/dev/null || true; fi
  if [[ -n "${UI_PID:-}" ]]; then kill "$UI_PID" 2>/dev/null || true; fi
}
trap cleanup EXIT INT TERM

(
  cd "$ROOT/backend"
  DEMO_MODE=true .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
) &
API_PID=$!

VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1 npm run dev -- --host 127.0.0.1 --port 5173 &
UI_PID=$!

echo "API: http://127.0.0.1:8000/api/v1/health"
echo "UI:  http://127.0.0.1:5173"
wait
