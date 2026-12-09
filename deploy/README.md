# PolyGen container deployment

This stack deploys one FastAPI API process, persistent SQLite data/assets, and a
separate CPU tabular worker. It includes an optional NVIDIA Transformers worker.
The frontend can continue to deploy separately on Cloudflare Pages.

## Prerequisites

- Docker Engine and Docker Compose v2.
- A remote host with enough memory/CPU for the worker profiles you enable.
- A reverse proxy/TLS endpoint for internet-facing deployments.
- Cloudflare R2 credentials for artifact uploads and verification.
- A 32+ byte random `POLYGEN_AUTH_JWT_SECRET` and a separate 32+ byte
  `POLYGEN_FOUNDRY_WORKER_TOKEN`.
- Optional OpenAI-compatible model endpoint for AI workflow planning. For local
  Ollama on the Docker host, the default Compose endpoint is
  `http://host.docker.internal:11434/v1`; override it for remote inference.

Copy the repository's `.env.example` to `.env` at the repository root, then
fill in secrets and cloud/provider values. Never commit the populated file.

## Start API + CPU worker

From the repository root:

~~~bash
docker compose --env-file .env -f deploy/compose.yaml up -d --build api tabular-worker
docker compose --env-file .env -f deploy/compose.yaml ps
docker compose --env-file .env -f deploy/compose.yaml logs -f api tabular-worker
~~~

Verify the API health endpoint at `http://localhost:8000/api/health`. In
production, expose it only behind HTTPS and set `POLYGEN_CORS_ORIGINS` to the
actual frontend origin(s). Configure the Cloudflare Pages frontend's
`VITE_API_BASE_URL` to the public API origin plus `/api`.

## Enable optional NVIDIA text-classification worker

On a separate NVIDIA GPU worker host, install compatible NVIDIA drivers and the
NVIDIA Container Toolkit, then run:

~~~bash
docker compose --env-file .env -f deploy/compose.yaml --profile gpu up -d --build api tabular-worker transformers-worker
~~~

The Transformers worker installs the optional PyTorch/Transformers dependencies
and requests all GPUs. Adjust its Compose memory/CPU limits to the machine.
Do not run the GPU profile on an Intel UHD integrated-graphics laptop.

## Persistent data and operations

The named `polygen-data` volume stores the SQLite database, generated assets and
uploaded datasets. Back up the database using SQLite's backup API or a
consistent snapshot while the service is running; do not copy only the main
SQLite file while WAL transactions are active. Back up R2 objects separately.

Scale only the remote worker services after checking the real host capacity.
Do not horizontally scale the API on SQLite. Migrate to PostgreSQL and a
versioned migration system before multiple API replicas or larger concurrent
tenant workloads.

## Current boundaries

This is a deployable single-API/single-volume baseline, not a managed high-
availability stack. It does not provision Cloudflare, R2, DNS, TLS, secrets,
PostgreSQL, backups, monitoring, autoscaling or GPU hosts. Test actual R2
signatures and uploads, deployed worker claims, auth origin/CORS and Android
LAN/device connectivity in the target environment before production launch.
