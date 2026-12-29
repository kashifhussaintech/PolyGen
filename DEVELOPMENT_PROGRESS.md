# PolyGen development — 2026-12-29

## Phase 0 — verified
- HEAD 98dcd5e. Saved 40 unstaged and 22 untracked files in D:/PolyGenBackups/20261229-021335/files. Verified all 62 SHA-256 values against manifest.json and originals. No Git integration.
- Initial free bytes C: 187641856, D: 99262898176; free physical memory 708728 KiB. In Git Bash source D:/PolyGenBackups/20261229-021335/session.sh for project-only D: caches and isolated build root. No global settings changed.

## Phase 1
- Downloads/PolyGen-Retry.patch absent (git apply --check: file not found). Two identical PolyGen-Resume patches target frontend/demo, fail compatibility check, and were not applied. Implement retry regression locally instead.
- Reproduced failures before each change (2 retries, 3 recovery cases, 3 exception cases). Fixed both retry closures; list/detail and duplicate checks now expire running jobs after 30 minutes without updates and queued jobs after 15 minutes. Terminal states cannot be revived. New failures persist safe codes and API responses mask historical failure details.
- Focused pytest: 25 passed in 10.60s on isolated Python 3.11.9. No live inference.

## Phase 2 — verified in D:/PolyGenBuild/20261229-021335
- Full backend pytest: 177 passed in 40.35s. Text and PNG tests substituted only the remote prediction client, exercised provider dispatch, GLB validation, local storage and SQLite asset ownership. No cloud GPU usage; output quality and quota unverified.
- npm ci, Vitest (45 passed), TypeScript and Vite production build (13.97s), Capacitor sync passed. Scene and WebGPU chunks exceeded the 500 kB warning threshold.
- Gradle single worker: assembleDebug, compileReleaseJavaWithJavac and processReleaseMainManifest passed. Isolated Android user home produced a different debug signer. Rebuilt offline with standard Android user home; apksigner and CRC checks passed and the final certificate matches Phase 8. APK: D:/PolyGenBuild/20261229-021335/frontend/android/app/build/outputs/apk/debug/app-debug.apk. No installation or release signing.
- Reverified 62 backup hashes. Only routes, jobs, orchestrator and provider changed among originals. New work also touches test_image_generation.py, test_generation_reliability.py and this log. Backend diff check passed. Resource sample: C: 159 MiB free, D: 93148 MiB free, RAM 683 MiB free.

## Continuity prompt
Resume PolyGen on main without pulling/resetting. Read this log, recheck Git and disk space, source the D: session script, and refresh the isolated build copy with changed source only. Keep the standard Android signing identity. Compare PolyGen-Retry.patch if supplied; do not apply the unrelated Resume patches. Avoid paid inference without approval. Pending: live text/image verification and device smoke testing. Do not overwrite user work or inspect credentials.
