# PolyGen rehearsal for 20 December 2026

## Local checks

Review the working tree first. Keep local work intact and follow CLAUDE.md.
Run each block from the repository root in VS Code PowerShell. Record actual
passes, failures, skips and blockers separately. Keep secrets out of output.

```powershell
git status --short --branch
git diff --check
Push-Location frontend
try {
    npm.cmd test
    npm.cmd run build
    .\node_modules\.bin\playwright.cmd test tests/demo.spec.ts --workers=1 --reporter=list
} finally { Pop-Location }
```

The browser test launches its own Vite server on 5174 and intercepts the API.
It checks one image submission, a local triangle GLB, viewer state, controls
and downloaded bytes in three viewports. It uses no owner session or GPU.
A pass here leaves live inference, visual quality and phone behavior unverified.

Live browser tests in browser.spec.ts use a separate test backend on 8002.
They require a short-lived POLYGEN_BROWSER_SESSION from that isolated backend.
Real text submission also requires POLYGEN_LIVE_GENERATION=1. Leave both unset
for rehearsal. Never use a real owner session in automation.

Run the backend suite with isolated test storage after verifying its test
configuration. Avoid test helpers with hardcoded local paths or credentials.

```powershell
Push-Location backend
try { .\.venv\Scripts\python.exe -m pytest tests -q } finally { Pop-Location }
```

## Start Studio

Reuse healthy local services. If a port belongs to an unrelated process,
leave it alone. Restart a previously running Studio dev server after changing
Vite configuration. Run these in two separate terminals from the repo root.

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

```powershell
Set-Location frontend
npm.cmd run dev
```

From another terminal, check both the API and the Vite proxy.

```powershell
foreach ($port in 8000,5173) {
    $result = Invoke-RestMethod "http://127.0.0.1:$port/api/health" -TimeoutSec 5
    if ($result -ne 'ok') { throw "Health check failed on $port" }
    Write-Host "Healthy on $port"
}
```

The default web client uses /api. An explicit VITE_API_BASE_URL overrides it.
Check the browser request destination privately if health passes but login fails.
Use the intended owner database. Sign in privately before screen sharing.
Keep the existing password and authenticator enrollment intact.

## Two-minute walkthrough

- **0 to 20 seconds**. Open Create. Explain that Studio manages jobs and assets
  locally while a Hugging Face Space runs Shap-E inference.
- **20 to 50 seconds**. Show the text prompt "A red ceramic mug with one round
  handle". If GPU capacity is available, submit once and show the job state.
  Otherwise open a previously verified model in Library and call it a saved result.
- **50 to 85 seconds**. Orbit and zoom, toggle wireframe, reset, then open
  Library. Point out mesh counts and surface checks. Download the GLB.
- **85 to 110 seconds**. Open Foundry and show an existing experiment and
  its recorded run history. Distinguish saved runs from live training.
- **110 to 120 seconds**. Explain how GPU availability affects queue time.
  Show the image upload preview only if live image generation remains unverified.

Keep a previously downloaded GLB and a verified screenshot available locally.
An API health response does not establish GPU capacity. Check quota before
a live image run. Avoid repeated submissions, subscription changes or public
tunnels. Track Android hardware testing separately from a successful APK build.
