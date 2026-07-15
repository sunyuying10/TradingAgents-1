#!/usr/bin/env bash
# Dev mode: FastAPI (:8000, auto-reload) + Vite dev server (:5173, HMR, proxies
# /api to :8000). Open http://localhost:5173 — edits to the frontend hot-reload.
#
# For a one-port production-style run instead, build the frontend once
# (`cd web/frontend && npm run build`) and just start uvicorn — it serves the
# built SPA from web/frontend/dist at http://localhost:8000.
set -e
cd "$(dirname "$0")/.."
ROOT="$(pwd)"

"$ROOT/.venv/bin/python" -m uvicorn web.backend.main:app --reload --port 8000 &
BACK=$!
trap 'kill $BACK 2>/dev/null' EXIT

cd "$ROOT/web/frontend"
npm run dev
