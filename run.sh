#!/usr/bin/env bash
# One-command dev start: FastAPI on :8000 and Vite (HTTPS, LAN-visible for phones) on :5173
set -e
cd "$(dirname "$0")"
( cd backend && [ -d .venv ] || python3 -m venv .venv; . .venv/bin/activate && pip install -q -r requirements.txt \
  && uvicorn app.main:app --host 0.0.0.0 --port 8000 ) &
API=$!
trap "kill $API" EXIT
cd frontend && [ -d node_modules ] || npm install
npm run dev:https
