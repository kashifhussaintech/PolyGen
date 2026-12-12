# Owner access

The website and Studio are private by default. A new database has no owner and web registration is disabled. Only an operator with direct access to the server can enroll the single owner. Keep server access, hosting accounts, DNS, GitHub and database backups restricted to the owner.

## First sign-in

1. Use a private terminal on the machine that runs the service. Verify the printed database path. For the local Windows Studio run `./scripts/enroll-owner.ps1` from the repository root. Alternatively install backend/requirements.txt in your Python environment and run `python -m app.owner` from backend.
2. Use your existing Studio email and password to retain its project identity, or create an owner account with a unique passphrase of at least 16 characters. No existing account is selected automatically.
3. Enter the generated setup key in a time-based authenticator on your own device. Keep a recovery copy offline. Never share the key, terminal screenshots or codes. Confirm the code and use a fresh one at sign-in. The server and device clocks must agree.
4. Restart the Studio API and frontend using the same database. Open the UI and verify access to your projects. Signing out revokes the session on the server. A new login replaces the preceding session for that service. Sessions expire after one hour.

For Docker use the command inside the running container for the correct persistent database. Run each applicable command once, from a private terminal, with the same Compose environment file used to start the service.

```sh
docker compose exec api python -m app.owner
docker compose -f deploy/public.yaml exec public python -m app.owner
```

The website container uses its own database and needs separate enrollment. Use distinct authenticator labels. The website service is named public for compatibility. Never host site/dist as static files or expose the Vite development server. Use the protected FastAPI service behind HTTPS. Only the sign-in screen, minimal health and robots policy are public. A server-to-server Stripe sandbox webhook separately checks signed events. Browser indexing and anonymous leads are intentionally unavailable.

## Operating boundaries

- The Studio API binds to loopback in Compose. Keep it there or behind a private network and a trusted HTTPS proxy. Do not enable local preview mode in production. Production website cookies require HTTPS.
- Machine workers have separate credentials and job leases. Keep them on a private network. Set POLYGEN_FOUNDRY_WORKER_TOKEN to a unique high-entropy token of at least 32 characters. An absent or short token disables worker access.
- The account DB contains an authenticator seed. Restrict filesystem access, use encrypted storage and secure backups. A restored snapshot can contain old sessions. Stop services, restore offline, clear pg_owner_sessions and verify the owner before reconnecting.
- A trusted host operator can access data directly. Protect the hosting account and encryption keys separately. If a device is lost, isolate the host and use the offline recovery key. No remote password or MFA reset route is exposed.
- Keep R2 buckets private. Studio serves asset bytes after authorization. Previously issued cloud URLs may remain usable until their own expiry.
- Use this revision for installation. Previous ZIP packages predate the owner-only policy.
