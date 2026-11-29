param(
    [switch]$CommitAndPush,
    [switch]$PublicRepo
)
$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if ((Split-Path $ProjectRoot -Leaf) -ne "PolyGen") { throw "Safety stop: expected the project folder to be named PolyGen." }
Set-Location $ProjectRoot
Write-Host "=== POLYGEN DAY-ONE SETUP ===" -ForegroundColor Cyan
Write-Host "Project: $ProjectRoot"

$python = Get-Command py -ErrorAction SilentlyContinue
if (-not $python) { throw "Python Launcher not found. Install Python 3.11 and enable the py launcher." }
$pyVersion = & py -3.11 --version 2>&1
if ($LASTEXITCODE -ne 0) { throw "Python 3.11 is required. Found: $pyVersion" }
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { throw "Node.js 22+ is required." }
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw "npm is required." }

if (-not (Test-Path "backend\.venv\Scripts\python.exe")) { & py -3.11 -m venv backend\.venv }
& backend\.venv\Scripts\python.exe -m pip install --upgrade pip
& backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
if (-not (Test-Path ".env")) { Copy-Item ".env.example" ".env"; Write-Host "Created .env. Add Hugging Face and optional R2 credentials there." -ForegroundColor Yellow }

Push-Location backend
try { & ..\backend\.venv\Scripts\python.exe -m pytest -q; if ($LASTEXITCODE -ne 0) { throw "Backend tests failed." } }
finally { Pop-Location }

Push-Location frontend
try {
    if (-not (Test-Path "package-lock.json")) { npm install }
    else { npm ci }
    if ($LASTEXITCODE -ne 0) { throw "Frontend dependency installation failed." }
    npm run build
    if ($LASTEXITCODE -ne 0) { throw "Frontend production build failed." }
    npm test
    if ($LASTEXITCODE -ne 0) { throw "Frontend tests failed." }
}
finally { Pop-Location }

if ($CommitAndPush) {
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) { throw "Git is required to commit." }
    if (-not (Test-Path ".git")) { git init -b main }
    $remote = git remote get-url origin 2>$null
    if (-not $remote) {
        if (-not (Get-Command gh -ErrorAction SilentlyContinue)) { throw "GitHub CLI (gh) is required to create the PolyGen repository. Install gh and run gh auth login, then rerun with -CommitAndPush." }
        gh auth status
        if ($LASTEXITCODE -ne 0) { throw "Authenticate GitHub CLI first: gh auth login" }
        $visibility = if ($PublicRepo) { "--public" } else { "--private" }
        gh repo create kashifhussaintech/PolyGen $visibility --source . --remote origin
        if ($LASTEXITCODE -ne 0) { throw "Could not create kashifhussaintech/PolyGen. Check whether it already exists or choose the correct remote." }
    } elseif ($remote -notmatch "github\.com[:/]kashifhussaintech/PolyGen(?:\.git)?$") {
        throw "Safety stop: origin points to '$remote', not kashifhussaintech/PolyGen. No commit or push was performed."
    }
    Add-Content -Path "docs\DAILY_STATUS.md" -Value "`n- Day-one Git milestone: validated locally and committed/pushed by MASTER_SETUP.ps1 on $(Get-Date -Format yyyy-MM-dd)."
    git add .
    git status --short
    $staged = git diff --cached --quiet
    if ($LASTEXITCODE -eq 0) { Write-Host "No staged changes; nothing to commit." }
    else {
        git commit -m "chore: PolyGen day-one text-to-3D platform foundation"
        if ($LASTEXITCODE -ne 0) { throw "Git commit failed. Configure user.name and user.email." }
    }
    git push -u origin main
    if ($LASTEXITCODE -ne 0) { throw "Push failed. Check GitHub authentication and branch permissions." }
    Write-Host "Committed and pushed PolyGen day-one milestone." -ForegroundColor Green
}
Write-Host "Setup and validation completed. For local run: backend uvicorn app.main:app --reload --port 8000; frontend npm run dev." -ForegroundColor Green
