# Starts everything and prints the links.
$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot 'backend')
try { & ..\.venv\Scripts\python.exe -m educrm.local start; exit $LASTEXITCODE } finally { Pop-Location }
