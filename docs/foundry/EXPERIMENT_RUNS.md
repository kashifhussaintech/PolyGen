# PolyGen AI Model Foundry — Experiment Runs (Day 03)

This milestone adds a durable SQLite-backed experiment-run control plane. It is deliberately separate from model metadata: creating a model or experiment does not claim that training has happened.

## API

- POST /api/foundry/runs — enqueue an experiment for a model and validated dataset.
- GET /api/foundry/runs — list runs; optional project_id, model_id and status filters.
- GET /api/foundry/runs/{run_id} — inspect a run and its lifecycle/result.
- POST /api/foundry/runs/{run_id}/cancel — cancel a queued run.

The create endpoint accepts `model_id`, `dataset_id` and an optional JSON `parameters` object (maximum 50 KB). The model and dataset must belong to the same project; the dataset must have status `ready`; archived models are rejected.

## Worker contract

The service module `app.services.foundry_runs` exposes:

- `claim_next_run(worker_id)`: atomically claims the oldest queued run using SQLite `BEGIN IMMEDIATE`; concurrent workers cannot claim the same queued row.
- `complete_run(run_id, worker_id, metrics, artifact_uri=None)`: records finite numeric metrics and an optional artifact reference. Only the worker that claimed the run can complete it.
- `fail_run(run_id, worker_id, error)`: records a bounded failure message for the owning worker.
- `cancel_run(run_id)`: cancels queued work. Running work must be stopped cooperatively by its worker; this API does not falsely mark an active process as cancelled.

Run statuses are `queued`, `running`, `succeeded`, `failed` and `cancelled`. Parameters, metrics, timestamps, worker identity and attempt count are persisted. SQLite WAL mode and a write transaction protect the claim operation.

## Important execution boundary

This is the experiment control plane and worker contract, **not yet a configured training executor**. No local or remote model-training adapter is shipped in this milestone, and no endpoint reports a run as successful by itself. A run remains queued until a worker claims it and records a real result. The next milestone must connect an actual compute adapter (preferably remote GPU for this project's hardware constraints), add heartbeat/lease recovery and cooperative cancellation, and persist trained model artifacts before promoting a model version.

## Security and deployment

The existing API currently has no authentication/authorization layer. Do not expose dataset upload, experiment creation, run listing or cancellation endpoints to untrusted public traffic until project ownership and role-based authorization are implemented. Do not put provider credentials or secrets in run parameters.
