# PolyGen — AI Model Foundry + Generative 3D Workspace

PolyGen is a modular AI Model Foundry SaaS with a generative 3D workspace. It combines text/image-to-3D asset generation with project-scoped model configuration, datasets, experiment orchestration, worker execution, artifact verification, version promotion, and bounded AI workflow automation.

The laptop remains a lightweight control plane. Heavy 3D inference and optional model training run on remote GPU workers; supported tabular training can run on a CPU worker. Browser-side 3D rendering is separate from model inference.

## Product capabilities

### Generative 3D workspace
- Text-to-3D and image-to-3D generation through the configured Hugging Face Gradio Space running OpenAI Shap-E.
- PLY-to-GLB conversion, mesh validation, and a deterministic geometry-quality heuristic.
- Searchable asset library with quality filters and sorting.
- Interactive React Three Fiber / Three.js viewer with orbit controls, grid, environment lighting, and solid/wireframe inspection.
- Local asset storage for development and optional Cloudflare R2 object storage.

### AI Model Foundry
- User accounts, bearer-token sessions, projects, and project roles.
- Model catalog and project-scoped model/version metadata.
- Dataset Studio for CSV, JSON, and JSONL uploads, schema/row checks, preview, and SHA-256 integrity metadata.
- Persistent experiment runs with queueing, worker leases, heartbeats, retries, cancellation, and run telemetry.
- Artifact upload/verification with R2 object metadata and SHA-256 checks; promotion re-verifies the artifact.
- Bounded automation with manual, event, and scheduled triggers plus an allowlisted action set.

### Current executable model paths

| Path | Status | Execution notes |
|---|---|---|
| OpenAI Shap-E | Integrated | Text-to-3D and image-to-3D through the configured Hugging Face ZeroGPU Space; requires live Space availability and quota |
| scikit-learn tabular | Integrated | CPU worker path for supported classification/regression datasets |
| Hugging Face Transformers text classification | Optional | Separate worker dependencies; use a suitable CUDA host for accelerated execution |
| QLoRA causal-LM fine-tuning | Optional | Separate GPU worker profile; requires compatible NVIDIA/CUDA infrastructure and a user-provided base model |

The wider catalog includes capability categories that are not yet backed by executable worker adapters. Vision/object detection, image generation, audio/speech, general embeddings/RAG, anomaly detection, and model-family-specific 3D training must not be treated as shipped merely because they appear in catalog metadata. Model creation is metadata; version promotion is verified-artifact metadata. A general inference-serving endpoint, canary rollout, and rollback system are not yet implemented.

The local Ollama Qwen2.5:1.5B model is used as a constrained workflow planner. It proposes JSON plans that are validated against an allowlist; it is not an arbitrary shell, Python, SQL, or code-execution agent.

## Architecture

- **Frontend:** React 19, TypeScript, Vite, Tailwind, React Three Fiber, Drei, Three.js.
- **API/control plane:** FastAPI, Pydantic, Python 3.11+, SQLite WAL.
- **3D generation:** OpenAI Shap-E via Hugging Face Gradio/ZeroGPU; Trimesh conversion and validation.
- **Foundry workers:** scikit-learn CPU baseline; optional Transformers and QLoRA profiles.
- **Storage:** local filesystem by default; optional Cloudflare R2.
- **Automation:** persisted triggers and bounded allowlisted actions.

See [Architecture](docs/ARCHITECTURE.md), [Production Readiness](docs/PRODUCTION_READINESS.md), and [Cloud Deployment](docs/CLOUD_DEPLOYMENT.md).

## Local setup

Backend (Python 3.11 recommended):

```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Frontend in a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

## Validation

```powershell
# Backend
cd backend
pytest -q

# Frontend
cd ..\frontend
npm ci
npm test
npm run build
```

The GitHub Actions pipeline additionally validates worker tests, frontend dependency audit/build/tests, Docker images, and Compose configurations. GPU inference itself still requires a live remote Space smoke test.

## Security and deployment status

**Do not expose the current API publicly as a multi-tenant production service yet.** The Foundry APIs have project-role checks, but the legacy 3D jobs and assets routes are not consistently authenticated or tenant-scoped. Their legacy job/asset records do not yet carry a project/user owner. See the migration and acceptance gates in [Production Readiness](docs/PRODUCTION_READINESS.md).

SQLite WAL is suitable for local and small single-API deployments, not horizontal multi-replica production. Use a shared production database and migrations before scaling out. Keep Hugging Face and R2 credentials in server-side secrets, use HTTPS, and never put secrets in Vite `VITE_*` variables.

## Mobile status

The repository contains a Capacitor configuration, but the current `main` branch does not include a reproducible Android project or Android build scripts/dependencies. A locally built APK from an earlier working copy is not evidence that this branch can currently reproduce the native app. See [Android connectivity notes](docs/ANDROID_CONNECTIVITY.md).

## Resource constraints

Hugging Face ZeroGPU is best-effort shared GPU capacity with plan-dependent quotas and queueing. It is not a dedicated or guaranteed GPU allocation. Verify current provider limits before promising production throughput.
