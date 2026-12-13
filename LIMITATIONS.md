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

### Hosted Foundry requirements

On a Docker host, run `docker compose --env-file .env -f deploy/compose.yaml up -d --build api tabular-worker`. Expose the API through trusted HTTPS, configure `POLYGEN_CORS_ORIGINS`, enroll the owner, and set `POLYGEN_AUTH_JWT_SECRET` and `POLYGEN_FOUNDRY_WORKER_TOKEN`. Compose maps the latter to `POLYGEN_WORKER_TOKEN` and sets `POLYGEN_API_BASE_URL=http://api:8000/api`.

Upload a deduplicated CSV via `POST /api/foundry/datasets`, then submit `POST /api/foundry/runs`. The worker calls `POST /api/foundry/workers/runs/claim`. Configure `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` and `R2_BUCKET` for artifacts. The isolated test used `POLYGEN_FOUNDRY_LOCAL_TREES=true` with `serve_tree=true`, an option absent from the default Compose API environment.
