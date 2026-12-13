# Project: PolyGen (text/image to 3D generator)

## Structure
- backend/ FastAPI (Python 3.11) | frontend/ React + Vite + TypeScript + Three.js | frontend/android/ Capacitor | worker/ background worker (Docker) | gpu-space/ Hugging Face Gradio Space | site/ separate website | scripts/ setup scripts

## Commands (Windows PowerShell)
- Backend: cd backend; .\.venv\Scripts\Activate.ps1; uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
- Frontend dev: cd frontend; npm run dev
- Docker (API + worker): docker-compose up --build
- Backend tests: cd backend; pytest -q
- Frontend tests: cd frontend; npm run build; npm test

## Rules
- Never write secret values anywhere. Secrets live only in .env and frontend/.env.local, which are gitignored.
- Never commit .env files. Never print secret values in output or logs.
- Plan first when a task touches 3 or more files.
- Run the tests and show proof before saying a task is done.
- Use Context7 for library docs.