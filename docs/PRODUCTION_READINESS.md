# PolyGen production-readiness review

**Review date:** 2026-12-10  
**Reviewed revision:** `062f7d27d92eac825dca91606737af4c7f2d176d`  
**Scope:** source-level review of the checked-in backend, frontend, worker/deployment files, and CI status. This is an engineering handover, not a penetration test or production certification.

## Release summary

The repository has a substantial working foundation: the Shap-E 3D pipeline, the Foundry project/model/dataset/run/artifact control plane, worker execution contracts, automation, and CI validation. The post-merge GitHub Actions run for the reviewed main commit completed successfully.

**Release decision:** keep the current revision in development/staging. Do not expose the current 3D API paths as a public multi-tenant service until the P0 ownership and authorization work below is complete and cross-tenant tests pass.

## Implemented and covered

- React/TypeScript application and interactive GLB viewer.
- Shap-E text-to-3D and image-to-3D adapters through the configured Hugging Face Space.
- Mesh validation and the `polygen_geometry_heuristic_v1` geometry-quality report.
- SQLite-backed jobs, assets, Foundry projects, model metadata, datasets, experiment runs, artifacts, and automations.
- Foundry project roles and bearer-token authentication for Foundry resources.
- CSV/JSON/JSONL dataset registration, validation, preview, and SHA-256 metadata.
- Worker claim/lease/heartbeat/completion flow with capability declarations.
- R2 artifact verification and re-verification before model-version promotion.
- CPU tabular training worker; optional Transformers and QLoRA worker profiles.
- Bounded automation triggers and allowlisted actions.
- CI checks for backend/worker tests, frontend audit/build/tests, Docker builds, and Compose configuration validation.

## P0 — legacy 3D API tenant isolation

### Evidence in the reviewed source

The legacy endpoints in `backend/app/api/routes.py` — including `POST /api/jobs`, `POST /api/jobs/image`, `GET /api/jobs`, `GET /api/jobs/{job_id}`, `GET /api/assets`, and `GET /api/assets/{asset_id}/download` — do not currently declare `get_current_user` or a project-role dependency.

The legacy `jobs` and `assets` tables in `backend/app/services/jobs.py` and `backend/app/services/assets.py` do not include a `project_id` or `owner_user_id`. Therefore, adding bearer authentication to route handlers alone would not establish tenant isolation: an authenticated user could still access records created by another account if the shared list/get services remain unchanged.

### Required implementation sequence

1. Require a valid user and an editor-or-higher project role when submitting a 3D job. The request must identify the target project.
2. Add a safe SQLite migration for `project_id` and `owner_user_id` on legacy jobs and assets, plus a stable job-to-asset relationship where needed. Preserve existing rows; treat unowned legacy rows as inaccessible to ordinary tenant users until an explicit owner migration/recovery policy is chosen.
3. Propagate authenticated project/user context through background generation and asset persistence. Never infer ownership from a client-supplied asset/job ID.
4. Scope list, status, and download queries by project membership. Return a non-enumerating not-found response for cross-tenant identifiers.
5. Update frontend calls to use `authenticatedFetch`; replace direct download anchors with an authenticated fetch/blob or short-lived tenant-authorized download URL.
6. Add tests for anonymous denial, member role enforcement, cross-project job polling denial, cross-project asset listing denial, cross-project download denial, and preservation of existing unowned rows.
7. Add per-user/project generation quotas and bounded request/concurrency limits before exposing GPU-backed generation publicly.

### Acceptance gate

Close P0 only when the migration is tested against a copy of a pre-existing database, the full backend/frontend suites pass, and cross-tenant API tests prove that one project cannot enumerate, poll, or download another project's jobs/assets.

## P1 — production platform hardening

| Area | Current boundary | Required before production |
|---|---|---|
| Browser sessions | Access/refresh tokens are held in browser session storage | Prefer secure HttpOnly SameSite cookies with CSRF protection; review token lifetime, XSS exposure, logout, and refresh rotation |
| Database | SQLite WAL is the default | PostgreSQL plus versioned migrations for multi-instance deployments, with backup/restore and migration rehearsals |
| API protection | Foundry resources have role checks; legacy 3D APIs need P0 work | Add request quotas, per-project concurrency limits, upload throttling, audit events, and abuse monitoring |
| Account lifecycle | Registration/login/refresh/logout are present | Add email verification, account recovery, MFA/SSO policy, and admin/user lifecycle operations as requirements mature |
| Storage | Local fallback and optional R2 | Enforce tenant-scoped object keys, signed download authorization, retention/deletion policy, and orphan cleanup |
| Deployment | Docker/Compose definitions exist | Provision API host, secrets, HTTPS, domains, health monitoring, backups, and a documented rollback procedure |
| Mobile | Capacitor config exists in this branch | Add pinned Capacitor dependencies, checked-in reproducible Android project/build scripts, HTTPS API configuration, and device CI/smoke tests |
| Approval workflow | Automation has bounded allowlisted actions | Add a durable approval state machine before external customer messaging, financial operation, destructive database action, or code merge/deployment automation |

## P2 — roadmap, not shipped capability

- General inference-serving endpoints, model deployment, canary rollout, and rollback.
- Vision, object detection/segmentation, audio/speech, image-generation, embeddings/RAG, and anomaly-detection worker adapters.
- Visual workflow canvas and user-configurable approval nodes.
- Multi-provider 3D generation beyond the currently integrated Shap-E path.
- Advanced asset optimization, thumbnails, texture processing, LOD, and compression.
- Production observability: structured tracing, metrics, queue dashboards, provider/quota telemetry, and alerting.

Catalog metadata alone is not proof that a model family or task can execute. Keep UI and API status labels tied to registered, tested worker capabilities.

## Operational checks

Run these from the repository root in PowerShell:

```powershell
Set-Location .\backend
pytest -q

Set-Location ..\frontend
npm ci
npm test
npm run build

Set-Location ..
docker compose config
docker compose -f worker\compose.yaml config
```

For a GPU smoke test, deploy the intended Hugging Face Space revision, verify its health, submit one text prompt and one reference image through the API, download the resulting GLB, and confirm mesh validation, quality report, and asset persistence. CPU CI cannot validate remote GPU availability or provider quotas.

## Reviewed main CI

- Main commit: `062f7d27d92eac825dca91606737af4c7f2d176d`.
- GitHub Actions run: [PolyGen CI #191](https://github.com/kashifhussaintech/PolyGen/actions/runs/48365365804).
- Result: completed successfully on 2026-12-09.
- CI validates the configured software pipeline; it does not close the P0 tenant-isolation gap or prove live ZeroGPU/R2 production readiness.
