# Clears all demo data, including anything visitors typed.
$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot 'backend')
try { & ..\.venv\Scripts\python.exe -m educrm.local reset; exit $LASTEXITCODE } finally { Pop-Location }
