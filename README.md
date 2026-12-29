# PolyGen — Generative Text-to-3D Asset Pipeline

PolyGen is a modular text-to-3D workspace. It runs the UI/API and metadata on the local machine while delegating heavy Shap-E inference to a Hugging Face ZeroGPU Gradio Space. Generated GLB assets can be stored in Cloudflare R2; local storage remains available for development.

## Stack
- Frontend: React, TypeScript, Vite, Tailwind, React Three Fiber, Drei
- Backend: FastAPI, Python 3.11+, Pydantic, SQLite, background jobs
- AI: OpenAI Shap-E on Hugging Face ZeroGPU via Gradio Client
- Storage: Cloudflare R2 (optional) or local disk
- 3D: Trimesh conversion/validation, GLB output

## Private access

[Enroll the owner locally](docs/OWNER.md) before signing in. Studio and the [separate website](site/README.md) require an owner password and a fresh authenticator code. Previous tokens and public registration are disabled. Keep the API local and protect the database and backups.

## First run on Windows

Use a new folder. Install 64-bit Python 3.11, Node.js 22.12 or newer with npm, and an authenticator app. Open PowerShell in the extracted folder containing this README. The paths below assume you stay there. Allow several minutes for the downloads.

### 1. Prepare the application

Run each line separately. If the Python launcher cannot find 3.11, replace the first command with the second example below.

```powershell
py -3.11 -m venv backend\.venv
```

Alternative for a per-user Python installation

```powershell
& "$env:LOCALAPPDATA\Python\pythoncore-3.11-64\python.exe" -m venv backend\.venv
```

Then install the API, local Foundry trainer and Studio dependencies.

```powershell
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt -r worker\requirements.txt -r worker\requirements-dev.txt
npm.cmd --prefix frontend ci
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

Leave the GPU settings empty for a local login or the Iris experiment. To generate meshes, configure the Space below before starting the servers. Never put a private token in a VITE variable. Keep demo access disabled on any shared server.

### 2. Enroll the owner once

```powershell
Push-Location backend
.\.venv\Scripts\python.exe -m app.owner
Pop-Location
```

Choose an email and a unique passphrase of at least 16 characters. Enter the private key shown in your authenticator as a time-based account. Save a secure recovery copy. Enter the six-digit code and wait for the next code before signing in. If an owner exists, skip enrollment. Never post the key or your terminal output.

### 3. Start the API and Studio

In the first PowerShell window run

```powershell
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Check [API health](http://127.0.0.1:8000/api/health). In a second window at the project root run

```powershell
$env:VITE_API_BASE_URL='/api'
npm.cmd --prefix frontend run dev
```

Open [Studio](http://127.0.0.1:5173) and sign in. Stop each server with Ctrl+C. The default database is backend/data/polygen.db and local meshes live under backend/storage/assets. Keep both private.

For a 403 check the browser Network tab. Studio should send one POST to /api/auth/login through Vite. The separate website uses /owner/login and rejects foreign origins. Check its configured SITE_ORIGIN and proxy host. A 401 can mean an expired or reused code. After a 429 wait 15 minutes. Check recent jobs before repeating an interrupted submission.

## Enable cloud inference
Deploy `gpu-space/` as a Hugging Face Gradio Space and select ZeroGPU hardware in its settings. Set `POLYGEN_HF_SPACE_ID=your-account/your-space` and (for private Spaces) `HF_TOKEN` in the backend environment. See [cloud deployment](docs/CLOUD_DEPLOYMENT.md).

## Enable Cloudflare R2
Set `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, and `R2_BUCKET` in the backend environment. Without these values, assets remain on local disk.

## Validation

Run in a disposable extraction with no personal data. Use a new empty temporary path for each test run. The trainer fits an Iris classifier, checks validation accuracy and predicts one excluded row. Its temporary artifact is discarded.

```powershell
$python=(Resolve-Path backend\.venv\Scripts\python.exe).Path
& $python -m pip check
& $python worker\demo_tabular.py
Push-Location backend
& $python -m pytest tests -q --basetemp="./test-temp-$(New-Guid)"
Pop-Location
Push-Location worker
& $python -m pytest tests -q --basetemp="./test-temp-$(New-Guid)"
Pop-Location
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
```

For the browser fixture tests, run these commands from the root. They check controls and download integrity without calling a GPU.

```powershell
Push-Location frontend
npx.cmd playwright install chromium
npx.cmd playwright test tests/demo.spec.ts tests/viewer.spec.ts --project=chromium --workers=1 --reporter=list
Pop-Location
```

For an Android debug APK install Android Studio with the SDK, set ANDROID_HOME and JAVA_HOME, and run `npm.cmd --prefix frontend run android:debug`. The APK appears in frontend/android/app/build/outputs/apk/debug. See [Android connectivity](docs/ANDROID_CONNECTIVITY.md) before connecting a device.

## Limitations

The included Shap-E Space generates a single GLB from text or one reference image. It does not guarantee accurate dimensions, fine detail, complete surfaces or print-ready geometry. Inspect the mesh before reuse. Queue depth, GPU availability, inference and transfer time vary. A job can time out or return an empty mesh. Foundry's local training fallback covers scikit-learn tabular classification and regression. Other jobs need a compatible worker.

See the [demo checklist](DEMO_CHECKLIST.md) before presenting.

ZeroGPU has a daily allowance. Run a real GPU smoke test after deployment. Keep authentication, quotas, rate limits and private storage enabled.
