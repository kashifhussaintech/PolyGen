# PolyGen remote training worker — v0.1

The worker is an independently deployable Python process. It does not run inside
the FastAPI request process and does not install training libraries into the web
frontend or backend environment.

## Current adapters

The built-in adapter performs real scikit-learn tabular classification and
regression. It supports CSV, JSON arrays of row objects, and JSONL. It uses a
train/validation split, numeric imputation/scaling, categorical imputation/one-hot
encoding, a random forest model, and weighted classification or regression
metrics. The worker saves a model.joblib bundle with its preprocessing
pipeline and metadata.

An optional Hugging Face Transformers adapter performs text-classification
fine-tuning with a train/validation split, weighted F1 and accuracy. It can use
CUDA when available. Install worker/requirements-transformers.txt to enable it.
The worker advertises the capability only when torch and transformers are
installed.

A second optional adapter performs causal language-model supervised fine-tuning
with 4-bit NF4 QLoRA and PEFT. It accepts either a text column or prompt/response
columns, masks prompt tokens from the loss for instruction pairs, uses gradient
accumulation and gradient checkpointing, and saves an adapter bundle with
training/evaluation loss and perplexity. It requires a CUDA-enabled worker plus
torch, transformers, peft, bitsandbytes and accelerate. Install
worker/requirements-llm.txt. The worker advertises transformers/text-generation
only after verifying these dependencies and torch.cuda.is_available().

Vision, diffusion, Shap-E and audio training still require additional adapters
and worker images; this worker does not claim those model families.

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

## Container deployment

The remote worker runs as a non-root user in a read-only container. Configure
these environment variables in the deployment environment (do not commit a
.env file containing secrets):

- POLYGEN_API_BASE_URL=https://YOUR_API_HOST/api
- POLYGEN_WORKER_TOKEN=<the same server-side POLYGEN_FOUNDRY_WORKER_TOKEN>
- POLYGEN_WORKER_ID=tabular-worker-01

Build and start the CPU tabular worker:

~~~bash
cd worker
docker compose -f compose.yaml up -d --build tabular-worker
docker compose -f compose.yaml logs -f tabular-worker
~~~

On a separate NVIDIA GPU host with compatible NVIDIA drivers and the NVIDIA
Container Toolkit installed, use the optional Transformers classification
profile:

~~~bash
cd worker
docker compose --profile gpu -f compose.yaml up -d --build transformers-worker
docker compose --profile gpu -f compose.yaml logs -f transformers-worker
~~~

For CUDA QLoRA text-generation fine-tuning, use the separate profile:

~~~bash
cd worker
docker compose --profile qlora -f compose.yaml up -d --build qlora-worker
docker compose --profile qlora -f compose.yaml logs -f qlora-worker
~~~

The QLoRA profile installs worker/requirements-llm.txt and requests all GPUs.
It has a 24 GB container memory limit and an 8 GB temporary cache. Actual
memory needs depend on the model, sequence length, batch size and GPU
architecture. Confirm the installed PyTorch build matches the host CUDA runtime
and that bitsandbytes supports the selected GPU. The worker will not advertise
text-generation without a detected CUDA device.

Do not start GPU profiles on the Intel UHD laptop. Use a separate remote GPU
host. Stop with docker compose down from the same directory.

## Worker installation


Use Python 3.11 or 3.12 on a remote Linux/Windows worker with adequate memory.
For the current 20 MB dataset limit, start with 2–4 CPU cores and 4–8 GB RAM
for the scikit-learn profile. The Transformers and QLoRA adapters require
separately provisioned compute; QLoRA requires a compatible NVIDIA CUDA GPU.
Do not install GPU dependencies on the Intel UHD 620 development laptop.

From the repository root:

~~~powershell
cd worker
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
# Optional: enable Transformers text classification.
# pip install -r requirements-transformers.txt
# Optional: enable QLoRA text generation (CUDA/NVIDIA GPU required).
# pip install -r requirements-llm.txt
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
   the run-scoped dataset, verifies its SHA-256, trains with the matching adapter,
   records metrics, uploads a model artifact through a short-lived R2 presigned
   URL, and asks the API to stream and verify the uploaded bytes before marking
   the run succeeded.
6. After a successful run, use Foundry's Promote version action to create an
   immutable model version linked to the verified artifact, source run and
   evaluation metrics. Promotion is not a live inference deployment.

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
- The same worker process polls automation runs, recovers expired automation
  leases and ticks due schedules. It executes only the validated, allowlisted
  workflow actions shipped by the backend.

## Security and production notes

The current authentication foundation uses short-lived bearer access tokens,
rotating refresh tokens and database-backed sign-in/registration rate limits.
For internet-facing production, move refresh sessions to Secure, HttpOnly,
SameSite cookies with CSRF protection; add email verification, MFA/SSO,
audit logging, secret rotation and account recovery. Keep worker credentials
in a secret manager, not a worker .env committed to source control.

AI automation planning defaults to local Ollama at
http://127.0.0.1:11434/v1 with qwen2.5:1.5b. Configure
POLYGEN_AUTOMATION_LLM_BASE_URL, POLYGEN_AUTOMATION_LLM_MODEL and optionally
POLYGEN_AUTOMATION_LLM_API_KEY for a hosted OpenAI-compatible endpoint. The
model produces a proposal only; a project editor reviews and saves it. A
running worker polls queued manual/event runs and scheduled workflows.

The current metadata database uses SQLite WAL and is suitable for local/small
deployments. Use PostgreSQL with a proper migration layer before horizontal
multi-instance production, and put workers/API behind TLS and network controls.
