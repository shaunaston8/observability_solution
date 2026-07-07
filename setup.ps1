# RiskLens one-shot setup (Windows). Prereqs: Python 3.11+, Node 18+.
$ErrorActionPreference = "Stop"
Write-Host "== RiskLens setup ==" -ForegroundColor Cyan

if (-not (Test-Path .venv)) { python -m venv .venv }
& .venv\Scripts\python -m pip install --quiet -r requirements.txt
Write-Host "Python dependencies installed."

& .venv\Scripts\python -m backend.generators.generate_data
Write-Host "Synthetic dataset generated (seed 42)."

Push-Location frontend
npm install --silent
Pop-Location
Write-Host "Frontend dependencies installed."

Write-Host ""
Write-Host "Setup complete. Set ANTHROPIC_API_KEY for live LLM diagnosis, then: .\run.ps1" -ForegroundColor Green
