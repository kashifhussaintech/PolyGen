# PolyGen demo limits

- Live generation depends on the Hugging Face Space and available GPU quota. A red cube passed FastAPI generation and Three.js geometry loading. Browser rendering and image input remain unverified.
- The Foundry demo trains locally on Iris and discards its temporary model. One validation split cannot establish accuracy on other datasets. The hosted worker and dashboard were not tested.
- The debug APK requires a trusted HTTPS backend. Device installation and interaction remain untested.

## Demo from the repository root

Use separate PowerShell terminals for the first two commands. Open http://127.0.0.1:5173 and sign in with the enrolled owner account.

```powershell
backend\.venv311\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --port 8000
$env:VITE_API_BASE_URL='/api'; npm.cmd --prefix frontend run dev
backend\.venv311\Scripts\python.exe worker/demo_tabular.py
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/android-debug.ps1
```
