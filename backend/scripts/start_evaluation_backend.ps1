$ErrorActionPreference = 'Stop'
Set-Location (Resolve-Path (Join-Path $PSScriptRoot '..'))

# This path is the only database this helper may create or import into.
$evaluationDatabase = Join-Path (Get-Location) 'evaluation-data\twiggy-evaluation.sqlite3'
$env:APP_ENV = 'evaluation'
$env:DATABASE_URL = 'sqlite:///./evaluation-data/twiggy-evaluation.sqlite3'
$env:EVALUATION_DATABASE_PATH = $evaluationDatabase
$env:AUTO_CREATE_TABLES = 'true'
$env:MCP_INTERNAL_BASE_URL = 'http://127.0.0.1:8001'
$env:MCP_ALLOWED_HOSTS = '["127.0.0.1:8001","localhost:8001"]'
$env:MCP_ALLOWED_ORIGINS = '[]'
$env:CORS_ALLOWED_ORIGINS = '[]'

Write-Host "Preparing isolated evaluation database: $([IO.Path]::GetFileName($evaluationDatabase))"
& .\.venv\Scripts\python.exe -m scripts.import_dataset
if ($LASTEXITCODE -ne 0) { throw 'Dataset import failed; evaluation server was not started.' }

Write-Host 'Starting evaluation-only backend at http://127.0.0.1:8001'
& .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001
exit $LASTEXITCODE
