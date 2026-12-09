# PolyGen single-node deployment

This deployment runs the FastAPI control plane and the remote training/automation worker as separate containers. It is a single-node baseline, not a high-availability production topology.

## 1. Prepare secrets and configuration

Copy `.env.example` to `.env` in the repository root. Generate separate random values for `POLYGEN_AUTH_JWT_SECRET` and `POLYGEN_FOUNDRY_WORKER_TOKEN`; never commit `.env`.

~~~powershell
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(64))"
~~~

Put the generated values into `.env`. Configure Cloudflare R2 (`R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET`) for durable experiment artifacts. Configure `POLYGEN_HF_SPACE_ID` and `HF_TOKEN` only when the 3D generation provider requires them.

Set `POLYGEN_CORS_ORIGINS` to the exact browser origins that will use the API. Do not use a wildcard for an authenticated deployment.

AI workflow planning defaults to local Ollama at `http://127.0.0.1:11434/v1` when no endpoint is supplied. In Docker, `127.0.0.1` refers to the API container itself. To use Ollama on the Docker host, set `POLYGEN_AUTOMATION_LLM_BASE_URL` to a host-reachable address such as `http://host.docker.internal:11434/v1` and ensure the host model service accepts connections from the Docker network. Alternatively use a private OpenAI-compatible inference service and set `POLYGEN_AUTOMATION_LLM_MODEL` and `POLYGEN_AUTOMATION_LLM_API_KEY`.

## 2. Build and start API plus worker

~~~powershell
docker compose config
docker compose build
docker compose up -d
docker compose ps
~~~

The API is published on port 8000 by default. Set `POLYGEN_API_PORT` in `.env` to change the host port. The worker connects to the API over the private Compose network and does not publish a host port.

To inspect logs:

~~~powershell
docker compose logs --tail 200 api
docker compose logs --tail 200 worker
~~~

To update after pulling a new release:

~~~powershell
docker compose build --pull
docker compose up -d
~~~

## 3. Enable optional Transformers and QLoRA training

The default root Compose worker image includes scikit-learn classification and regression only. To enable the optional Hugging Face Transformers text-classification adapter in that image, set `POLYGEN_WORKER_INSTALL_TRANSFORMERS=true` and rebuild.

For CUDA QLoRA causal text-generation fine-tuning, use the separate GPU worker deployment under `worker/compose.yaml`:

~~~powershell
cd worker
docker compose --profile qlora -f compose.yaml up -d --build qlora-worker
docker compose --profile qlora -f compose.yaml logs -f qlora-worker
~~~

That profile installs `worker/requirements-llm.txt`, requests all GPUs, and only advertises the text-generation capability when the runtime detects CUDA and all optional dependencies. It requires an NVIDIA driver, NVIDIA Container Toolkit, a compatible PyTorch CUDA build, and sufficient GPU memory for the selected base model and sequence length. The default root Compose stack intentionally does not request GPUs and remains a portable CPU deployment. Do not install or run this profile on the Intel UHD 620 development laptop.

## 4. Verify the deployment

Check `http://localhost:8000/api/health` and `http://localhost:8000/docs`. Create an account, create a project, register a supported model, upload a ready dataset, and queue an experiment. With R2 configured and the worker online, the run should progress through queued, running, succeeded; a verified artifact should appear in the run detail and can be promoted to a model version.

Automation workflows can be triggered manually, by dataset/experiment events, or by interval schedules. Their AI planner creates proposals for review; saving a proposal is a separate user action. `notification.emit` currently records activity in PolyGen; it does not send email, SMS or push notifications.

## 5. Operational limits and production hardening

- The Compose topology is single-node. SQLite WAL and a named volume are acceptable for a small installation, but multi-instance production requires PostgreSQL, schema migrations and an operational backup/restore process.
- Use a TLS reverse proxy in front of the API. Restrict R2 credentials to the required bucket and actions; store production secrets in a secrets manager.
- Back up SQLite consistently using the SQLite backup API or a quiesced snapshot that includes WAL state. Do not copy only the main `.db` file while writes are active.
- Set resource limits and monitoring appropriate to the host. The default worker is CPU-based; Transformer training should run on a separately provisioned remote machine with enough RAM/VRAM.
- The current account foundation does not yet include email verification, password reset, MFA/SSO, enterprise audit exports or HttpOnly cookie sessions. Treat these as prerequisites for a public multi-tenant commercial launch.
- Model promotion registers an immutable version linked to verified artifact bytes. It does not publish a live inference endpoint. Serving/deployment adapters and model rollback controls remain a separate release scope.
- Physical Android testing, live R2 upload/restore, production TLS, rate/load tests and real remote GPU execution must be performed in the target deployment environment.