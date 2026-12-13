# PolyGen demo limits

- Live generation depends on the Hugging Face Space and available GPU quota. A red cube passed FastAPI generation and Three.js geometry loading. Browser rendering and image input remain unverified.
- The standalone Iris demo discards its temporary model. A separate local HTTP worker test with duplicate rows removed scored 93.3% accuracy on 30 validation rows. Hosted execution and dashboard interaction remain unverified.
- The debug APK requires a trusted HTTPS backend. Device installation and interaction remain untested.

## Demo script

Before the two-minute demo, use separate PowerShell terminals at the repository root. Skip servers already running. Sign in at http://127.0.0.1:5173 with the enrolled owner account.

```powershell
backend\.venv311\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --port 8000
$env:VITE_API_BASE_URL='/api'; npm.cmd --prefix frontend run dev
```

In a third terminal, install the standard debug APK on one authorized USB phone before presenting.

```powershell
$adb = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe"
& $adb -d install -r frontend/android/app/build/outputs/apk/debug/app-debug.apk
```

1. **0:00–0:45 · 3D** Enter `a red cube`, click **Generate 3D asset**, and orbit the result. If queued, leave it running and move on.
2. **0:45–1:25 · Foundry** Run `backend\.venv311\Scripts\python.exe worker/demo_tabular.py`. Show the CSV training split, validation accuracy and weighted F1. Explain that this is a local worker demo.
3. **1:25–2:00 · Android** Run `& $adb -d shell am start -n com.polygen.studio/.MainActivity`. Show **Server URL**. If a trusted HTTPS deployment is available, enter its origin and tap **Check connection**. Otherwise stop at setup. The PC's loopback API is inaccessible from the phone.

If offline, say “Live 3D generation needs the GPU Space. I’ll show a previously saved asset if available, train the classifier locally, and show where Android connects.” Label saved results clearly.

## Phone test

1. Install the standard APK using the ADB command above. Confirm owner sign-in works and `POLYGEN_CORS_ORIGINS` includes `https://localhost`. Restart the API if you changed its environment.
2. Install once with `winget install --id Cloudflare.cloudflared -e`. In a new PowerShell at the repo root run `backend\.venv311\Scripts\python.exe scripts/demo_tunnel.py`. This temporarily exposes the API publicly. Keep the terminal open and the URL private.
3. Open PolyGen. If needed, sign out and tap **Change server**. Paste the printed `https://…trycloudflare.com` address into **Server URL**, tap **Check connection**, then sign in with the owner account and current authenticator code.
4. Enter `a red cube`, tap **Generate 3D asset** once, wait for the GPU job, then drag to rotate the model. Confirm the asset appears in the library.
5. Press Ctrl+C in PowerShell to close the tunnel. An already running backend stays up. Use **Change server** again when the URL changes.

## Hosted Foundry requirements

Set `POLYGEN_API_BASE_URL` to the hosted API URL ending in `/api`. Without it or complete R2 settings, scikit-learn classification and regression run locally with SQLite artifacts (16 MiB models, 1 MiB serving trees). Restart the API after environment changes. For a checkout, install the CPU worker dependencies in the backend environment with `backend\.venv311\Scripts\python.exe -m pip install -r worker/requirements.txt`. Compose uses its companion CPU worker.

On a Docker host, run `docker compose --env-file .env -f deploy/compose.yaml up -d --build api tabular-worker`. Expose the API through trusted HTTPS, configure `POLYGEN_CORS_ORIGINS`, enroll the owner, and set `POLYGEN_AUTH_JWT_SECRET` and `POLYGEN_FOUNDRY_WORKER_TOKEN`. Compose maps the latter to `POLYGEN_WORKER_TOKEN` and sets `POLYGEN_API_BASE_URL=http://api:8000/api`.

Upload a deduplicated CSV via `POST /api/foundry/datasets`, then submit `POST /api/foundry/runs`. The worker calls `POST /api/foundry/workers/runs/claim`. Configure `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` and `R2_BUCKET` for artifacts. The isolated test used `POLYGEN_FOUNDRY_LOCAL_TREES=true` with `serve_tree=true`, an option absent from the default Compose API environment.
