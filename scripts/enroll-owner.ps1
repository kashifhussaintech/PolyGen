# Run locally in an interactive PowerShell terminal on the machine hosting the API.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Push-Location (Join-Path $root "backend")
try {
    if (-not (Test-Path ".venv\Scripts\python.exe")) {
        & py.exe -3.11 -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw "Python 3.11 environment creation failed." }
    }
    & ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed." }
    & ".venv\Scripts\python.exe" -m app.owner
    if ($LASTEXITCODE -ne 0) { throw "Owner enrollment did not finish." }
} finally {
    Pop-Location
}
