# Prepares this PC: Python and web packages, portable tools, database, certificates. No admin rights needed.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
function Invoke-Checked { param([scriptblock]$Command) & $Command; if ($LASTEXITCODE) { throw "Failed: $Command" } }

if (-not (Test-Path .venv)) { Invoke-Checked { python -m venv .venv } }
Invoke-Checked { .\.venv\Scripts\python.exe -m pip install --quiet --disable-pip-version-check --only-binary :all: -r backend\requirements.txt }
Invoke-Checked { npm ci --prefix web --ignore-scripts --no-audit --no-fund }
Invoke-Checked { npm run build --prefix web }
Set-Location backend
Invoke-Checked { ..\.venv\Scripts\python.exe -m educrm.local init }
