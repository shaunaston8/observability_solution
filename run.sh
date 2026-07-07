#!/usr/bin/env bash
# RiskLens one-shot run: backend on :8000, frontend on :5173.
set -e
.venv/bin/python -m uvicorn backend.app.main:app --port 8000 &
BACK=$!
(cd frontend && npm run dev) &
FRONT=$!
trap "kill $BACK $FRONT" EXIT
echo "RiskLens running: UI http://localhost:5173 | API http://localhost:8000"
wait
