# PolyGen demo · 20 December 2026

Use a non-sensitive sample. Record the commit, device and outcome of each check. Leave untested steps unchecked.

## Prepare the deployment

- [ ] Review local changes against the deployment commit. Confirm the backend rate limits, request size limit, timeout, CORS allowlist and ownership checks are present in the deployed revision. Keep private configuration, databases and build outputs out of Git.
- [ ] Revoke exposed or shared demo keys, issue replacements, update private service settings and restart affected services. Replace exposed owner passwords and authenticator seeds. Verify old credentials fail. Never show codes, keys or logs in a screen share.
- [ ] Follow [owner setup](docs/OWNER.md). Check the authenticator clock and rehearse sign-in with a fresh code. Confirm the privacy contact, retention and deletion procedures, provider terms and output licensing before approving the Studio drafts.
- [ ] Deploy the included gpu-space app to Hugging Face with GPU access. Check the Space ID and both Gradio endpoints in the backend configuration. Supply a backend-only Hugging Face access token if required for the Space. Confirm quota and network access.
- [ ] Start FastAPI with a writable database and asset directory. Configure bucket credentials only if using R2. Serve the built Studio over HTTPS with the correct API base and allowed origin. Route Studio deep links to index.html and keep API routes separate. Serve the separate private website only through its owner gate.
- [ ] Request GET /api/health on the actual demo server. Check database connectivity, writable storage and Space configuration where reported. Verify authenticated provider status. A healthy API does not prove GPU availability.

## Rehearse the walkthrough

- [ ] Sign in. In Create, enter “A red ceramic mug with one round handle” and select Generate 3D asset. Check that POST /api/jobs succeeds once. Watch Recent generations poll GET /api/jobs for Queued, Running and Completed. Fast jobs may skip a visible intermediate state.
- [ ] Confirm GET /api/assets returns the new asset. The authenticated download at /api/assets/{id}/download supplies a local blob URL to the viewer. Confirm the new model appears. Drag to orbit, zoom, switch wireframe on and off, reset the view and download the GLB.
- [ ] If generation fails, read the job message and check Space capacity before resubmitting. Viewer Retry reloads the selected model. It does not submit a new job. Keep a previously verified library model ready and identify it as a saved example.
- [ ] Open AI Model Foundry, select a prepared project, choose Experiments and select View tracking on an existing run. Verify the run status and history. Have an owner-accessible model and dataset ready for new runs. Check the local tabular trainer or a compatible authenticated worker and artifact storage before promising live training.

## Verify on Android

From the repository root in PowerShell, run the following with the Android SDK and JDK installed.

```powershell
Set-Location frontend
npm.cmd run cap:sync
Set-Location android
.\gradlew.bat assembleDebug
adb devices
adb install -r ".\app\build\outputs\apk\debug\app-debug.apk"
```

- [ ] Check the merged debug manifest for disabled backups and cleartext. Confirm exactly one intended phone shows device status before installing. Authorize USB debugging on the phone if prompted.
- [ ] Open PolyGen, connect to the trusted HTTPS server reachable from the phone and sign in with a fresh code. For USB builds, keep the configured tunnel and Studio server running.
- [ ] Submit the sample, verify the output, drag to rotate, pinch to zoom, rotate the phone and check for clipping. Open Library and Foundry. Verify Back returns to Create and then follows history or exits. Sign out and disconnect debugging after the demo.
