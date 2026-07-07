#!/usr/bin/env bash
# RiskLens one-shot setup (macOS/Linux). Prereqs: Python 3.11+, Node 18+.
set -e
echo "== RiskLens setup =="
[ -d .venv ] || python3 -m venv .venv
.venv/bin/python -m pip install --quiet -r requirements.txt
.venv/bin/python -m backend.generators.generate_data
(cd frontend && npm install --silent)
echo "Setup complete. Set ANTHROPIC_API_KEY for live LLM diagnosis, then: ./run.sh"
