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

For Docker startup, readiness checks, backup commands and restore drills, see [Private pilot operations](docs/PRIVATE_PILOT.md).

## Local setup
Backend: `cd backend; py -3.11 -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -r requirements.txt; python -m app.owner; uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`
Frontend in a second terminal: `cd frontend; npm install; npm run dev`

## Enable cloud inference
Deploy `gpu-space/` as a Hugging Face Gradio Space and select ZeroGPU hardware in its settings. Set `POLYGEN_HF_SPACE_ID=your-account/your-space` and (for private Spaces) `HF_TOKEN` in the backend environment. See [cloud deployment](docs/CLOUD_DEPLOYMENT.md).

## Enable Cloudflare R2
Set `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, and `R2_BUCKET` in the backend environment. Without these values, assets remain on local disk.

## Validation
Backend: `cd backend; pytest -q`
Frontend: `cd frontend; npm run build; npm test`

## Limitations

The included Shap-E Space generates a single GLB from text or one reference image. It does not guarantee accurate dimensions, fine detail, complete surfaces or print-ready geometry. Inspect the mesh before reuse. Queue depth, GPU availability, inference and transfer time vary. A job can time out or return an empty mesh. Foundry's local training fallback covers scikit-learn tabular classification and regression. Other jobs need a compatible worker.

See the [demo checklist](DEMO_CHECKLIST.md) before presenting.

ZeroGPU has a daily allowance. Run a real GPU smoke test after deployment. Keep authentication, quotas, rate limits and private storage enabled.

## One-command Windows setup
From VS Code PowerShell at the project root run `powershell -ExecutionPolicy Bypass -File .\scripts\MASTER_SETUP.ps1`. To create a private `kashifhussaintech/PolyGen` GitHub repository, run `powershell -ExecutionPolicy Bypass -File .\scripts\MASTER_SETUP.ps1 -CommitAndPush` after installing GitHub CLI and running `gh auth login`. Add `-PublicRepo` only if you explicitly want a public repository. The script checks that any existing `origin` is exactly the PolyGen repository before pushing.
