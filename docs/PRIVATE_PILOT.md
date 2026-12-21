# Private pilot operations

Run a single API instance with a persistent local volume. Studio supports one enrolled owner. Keep the API bound to loopback or behind a private HTTPS gateway. Do not invite independent tenants into the owner account.

## First deployment

1. Configure the private environment per the README. Use a unique worker token and keep the existing volume when upgrading. Start only the API with `docker compose up -d --build api`.
2. On a **new** volume, run `docker compose exec api python -m app.owner` in a private terminal and follow [owner enrollment](OWNER.md). An unenrolled instance is intentionally unhealthy. On an existing deployment, investigate an unexpected empty database before enrolling anyone.
3. Check `curl -fsS http://127.0.0.1:8000/api/ready` on the host, adjusting the port if configured. Expect HTTP 200. Then run `docker compose up -d --build worker`. Inspect `docker compose ps` and confirm a worker poll succeeds.
4. Sign in and submit one non-sensitive test prompt. Confirm the job completes, the model opens and the downloaded GLB reopens. Check image generation separately. Record duration, provider usage and failures before raising limits.

## Monitoring and recovery

- `GET /api/health` returns JSON "ok" for a running process. Android clients still use it.
- `GET /api/ready` returns 200 for a readable active owner in an existing SQLite database opened in read/write mode and a successful temporary asset write. It returns 503 for local failures. Inspect API logs for the failed stage. Check volume mounts, free space, permissions for UID 10001 and enrollment. Compose gates worker startup only. Alert on persistent 503 responses and investigate before restarting.
- Neither probe consumes GPU quota or validates remote storage, worker credentials, session login or external availability. Monitor completed jobs and failure rates separately.

## Metadata backup and restore drill

Run from the backend directory in the environment that owns the database. In Docker, use a separate restricted backup mount accessible to UID 10001. Confirm the configured database path first. Use a new filename on a filesystem supporting hard links.

```sh
python -m app.operations snapshot /private-backups/pilot-001.db
python -m app.operations verify /private-backups/pilot-001.db
```

The SQLite backup API includes committed WAL changes. The command checks integrity and the active owner before publishing. It refuses to overwrite a file. Backups contain sensitive authentication data including the authenticator seed. Store encrypted copies off-host with access limited to the operator.

For a complete recovery point, pause submissions, drain running jobs and stop writers. Copy local assets, datasets, artifacts and versioned remote objects separately alongside the metadata snapshot. Preserve matching configuration in a secret store. Record the application commit and backup timestamp.

Rehearse on an isolated volume with external workers disabled. Verify the transferred copy, restore into an empty data directory without old WAL or SHM files, and mount matching storage. Confirm readiness, owner access and a known GLB download. Record elapsed restore time. Keep the original volume untouched until validation succeeds. Review and revoke restored sessions before reconnecting. A rollback should pair the previous application image with its matching pre-upgrade data.

## Before wider access

- Replace in-process generation tasks with a durable queue. Test duplicate submissions, interrupted inference and worker recovery.
- Enforce per-customer ownership and spending limits across jobs, downloads, datasets and worker calls before enabling registration.
- Run concurrent load and restore drills on staging. Set latency, failure and cost thresholds from measured results. Assign incident response and data deletion responsibilities.
