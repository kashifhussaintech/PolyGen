# PolyGen AI Model Foundry — Day 04: Experiment Tracking

Day 04 adds durable, worker-owned telemetry to the Day 03 experiment-run control plane.

## What is tracked

- **Events/logs:** append-only info, warning and error messages with JSON metadata.
- **Metric history:** finite numeric metric snapshots indexed by integer training step. A run can record one snapshot per step.
- **Checkpoints:** metadata records containing a checkpoint name, step, metrics and durable artifact URI.
- **Experiment history:** the existing run list remains the run-level history; the tracking endpoint returns each run's event, metric and checkpoint timelines.

## API

- POST /api/foundry/runs/{run_id}/events
- POST /api/foundry/runs/{run_id}/metrics
- POST /api/foundry/runs/{run_id}/checkpoints
- GET /api/foundry/runs/{run_id}/tracking?limit=100

Worker write requests require the `X-PolyGen-Worker-Token` header and include the worker_id that claimed the run in Day 03. Set `POLYGEN_FOUNDRY_WORKER_TOKEN` in the backend environment to a long random secret (at least 32 random bytes). If it is unset, telemetry write endpoints fail closed with HTTP 503. Invalid tokens receive HTTP 401. Do not commit the secret or put it in frontend code.

## Worker usage

A worker first claims a queued run through the existing service contract, then periodically posts events and metric snapshots using the same worker ID. It should upload checkpoint bytes to R2/S3/Hugging Face or another durable object store before registering the resulting URI. Supported URI prefixes are `https://`, `s3://`, `r2://` and `hf://`.

Example metric payload:

```json
{
  "worker_id": "gpu-worker-01",
  "step": 10,
  "metrics": { "train_loss": 0.42, "validation_accuracy": 0.87 }
}
```

## Integrity rules

- Only the worker currently owning a running experiment can append tracking records.
- Metrics must be finite numeric values; booleans, strings, NaN and infinity are rejected.
- Duplicate metric snapshots for the same run and step are rejected.
- Checkpoint names and steps must be unique within a run.
- Tracking history is bounded to 500 records per collection per response.
- Events and tracking records are append-only; the API does not silently rewrite prior measurements.

## Execution boundary

This milestone stores telemetry and checkpoint references; it does **not** add the training executor, upload checkpoint bytes, or make a run succeed. A checkpoint record is not proof that the referenced object exists. The worker must verify upload success before registering a checkpoint. Runs remain queued until a real worker claims them, and only the worker can report actual completion through the Day 03 service contract.

## Security and deployment

Keep the API on a trusted network until user authentication, project ownership and RBAC are implemented. The worker token is a shared secret for machine-to-machine telemetry, not a replacement for user authentication or tenant isolation. Use HTTPS in deployed environments and rotate the token if it is exposed.
