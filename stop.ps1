# Stops everything this project started.
$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot 'backend')
try { & ..\.venv\Scripts\python.exe -m educrm.local stop; exit $LASTEXITCODE } finally { Pop-Location }
