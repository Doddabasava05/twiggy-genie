$ErrorActionPreference = 'Stop'
Set-Location (Resolve-Path (Join-Path $PSScriptRoot '..'))
$env:APP_ENV = 'evaluation'
$env:DATABASE_URL = 'sqlite:///./evaluation-data/twiggy-evaluation.sqlite3'
$env:EVALUATION_DATABASE_PATH = Join-Path (Get-Location) 'evaluation-data\twiggy-evaluation.sqlite3'
$env:AUTO_CREATE_TABLES = 'true'
& .\.venv\Scripts\python.exe -m scripts.verify_evaluation_isolation
exit $LASTEXITCODE
