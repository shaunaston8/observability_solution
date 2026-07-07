# RiskLens one-shot run (Windows): backend on :8000, frontend on :5173.
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot

Start-Process -WorkingDirectory $root -FilePath "$root\.venv\Scripts\python.exe" `
  -ArgumentList "-m", "uvicorn", "backend.app.main:app", "--port", "8000"
Start-Process -WorkingDirectory "$root\frontend" -FilePath "cmd.exe" `
  -ArgumentList "/c", "npm run dev"

Start-Sleep -Seconds 4
Start-Process "http://localhost:5173"
Write-Host "RiskLens running: UI http://localhost:5173 | API http://localhost:8000" -ForegroundColor Green
Write-Host "Close the two spawned windows to stop."
