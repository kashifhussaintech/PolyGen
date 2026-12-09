# PolyGen remote training worker — v0.1

The worker is an independently deployable Python process. It does not run inside
the FastAPI request process and does not install training libraries into the web
frontend or backend environment.

## Current adapter

The built-in adapter performs real scikit-learn tabular classification and
regression. It supports CSV, JSON arrays of row objects, and JSONL. It uses a
train/validation split, numeric imputation/scaling, categorical imputation/one-hot
encoding, a random forest model, and weighted classification or regression
metrics. The worker saves a model.joblib bundle with its preprocessing
pipeline and metadata.

This adapter does not fine-tune transformer/LLM, vision, diffusion, Shap-E or
audio models. Those require separate framework-specific adapters and worker
images. The claim request advertises only scikit-learn, classification,
and regression, so this worker will not claim other model families.

## Backend configuration

Set the following server-side values in the backend environment. Generate both
secrets independently; never commit them or put them in frontend environment
variables.

- POLYGEN_AUTH_JWT_SECRET: random signing secret of at least 32 bytes.
- POLYGEN_FOUNDRY_WORKER_TOKEN: random worker API secret of at least 32 bytes.
- R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET: Cloudflare R2 credentials and bucket with object read/write permission.

The backend also needs an HTTPS origin accessible from the remote worker. Restart
the API after changing environment variables. Confirm the health endpoint and
that the /api/providers response reports the configured storage.

## Worker installation

Use Python 3.11 or 3.12 on a remote Linux/Windows worker with adequate memory.
For the current 20 MB dataset limit, start with 2–4 CPU cores and 4–8 GB RAM.
GPU is not used by this first scikit-learn adapter; it is intended as a working
remote execution baseline and a contract for future GPU adapters.

From the repository root:

~~~powershell
cd worker
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
$env:POLYGEN_API_BASE_URL = "https://YOUR_API_HOST/api"
$env:POLYGEN_WORKER_TOKEN = "YOUR_WORKER_SECRET"
$env:POLYGEN_WORKER_ID = "tabular-worker-01"
python -m polygen_worker
~~~

One-shot smoke execution:

~~~powershell
python -m polygen_worker --once
~~~

For Linux, activate .venv/bin/activate and use the same environment variables.

## Create a supported experiment

1. Sign in to PolyGen and create/select a project.
2. Register a model with framework scikit-learn and task type classification
   or regression. Set configuration.target_column (or send it as a run
   parameter).
3. Upload a CSV/JSON/JSONL dataset with matching project membership and wait for
   validation status ready.
4. Create an experiment. Supported parameters are target_column, test_size
   (0.1–0.4), random_state, n_estimators (10–1000), max_depth (1–80 or
   null), and min_samples_leaf (1–100).
5. The worker claims the run with a random expiring lease, renews it, downloads
   the run-scoped dataset, verifies its SHA-256, trains, records metrics, uploads
   a model artifact through a short-lived R2 presigned URL, and asks the API to
   stream and verify the uploaded bytes before marking the run succeeded.

## Operational behavior

- Claims are capability-filtered; unsupported tasks remain queued for a worker
  that advertises a matching adapter.
- Lease duration is 30–600 seconds. The worker renews the lease about every
  third of the lease duration.
- Expired leases are requeued until the configured attempt limit, then failed.
- Running cancellations are cooperative. The worker checks the cancellation
  flag during heartbeats and after training.
- Worker writes require both the shared worker token and the per-run lease token.
- Artifact records remain pending until R2 HEAD checks and a streamed SHA-256
  digest verify the uploaded content.
- Artifact uploads larger than 512 MB are rejected. The tabular adapter has a
  lower 20 MB dataset limit.
- A verified upload that is cancelled before run completion remains an
  unpromoted artifact; garbage collection is a separate maintenance task.

## Security and production notes

The current authentication foundation uses bearer access tokens in browser
session storage and rotating refresh tokens. For internet-facing production,
migrate browser sessions to Secure, HttpOnly, SameSite cookies with CSRF
protection; add email verification, sign-in rate limits, MFA/SSO, audit logging,
secret rotation, and account recovery. Keep worker credentials in a secret
manager, not a worker .env committed to source control.

The current metadata database uses SQLite WAL and is suitable for local/small
deployments. Use PostgreSQL with a proper migration layer before horizontal
multi-instance production, and put workers/API behind TLS and network controls.
