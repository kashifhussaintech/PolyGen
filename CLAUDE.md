# PolyGen: Text/Image to 3D Generator

## Structure
- **backend/** FastAPI (Python 3.11), SQLite, pytest
- **frontend/** React 19 + Vite 6 + TypeScript + Three.js/R3F, Vitest, Tailwind
- **frontend/android/** Capacitor Android build
- **worker/** Background worker (Docker)
- **gpu-space/** Hugging Face Gradio Space (Shap-E)
- **site/** Separate website
- **scripts/** Setup scripts

## Verified Commands (Windows PowerShell)
```powershell
# Backend server
cd backend; .\.venv\Scripts\Activate.ps1; uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# Frontend dev server
cd frontend; npm run dev

# Docker (API + worker)
docker-compose up --build

# Backend tests (141 pass)
cd backend; $env:PYTHONPATH="."; .\.venv\Scripts\python -m pytest tests/ -q

# Frontend tests (26 pass)
cd frontend; npm run build; npx vitest run
```

## Rules
- **Secrets**: Never write/commit/print secrets. Only `.env` and `frontend/.env.local` (both gitignored).
- **Efficiency**: Plan before touching 3+ files. Run tests & show proof. Use Context7 for library docs.
- **Deny reads**: `.env*`, `frontend/.env.local`, `node_modules/`, `.venv/`, `dist/`, `backend/data/`, `backend/storage/`, `*.pem`, `*.key`