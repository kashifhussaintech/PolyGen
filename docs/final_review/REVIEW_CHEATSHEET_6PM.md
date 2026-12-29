# PolyGen — Infotact Final Review Cheatsheet (6:00 PM IST)

**Project:** PolyGen — Generative Text-to-3D & Image-to-3D Asset Pipeline (`ITS/GAI/1273`)  
**Repo:** `kashifhussaintech/PolyGen` (`C:\Users\Admin\Projects\polygon\PolyGen`)

---

## 1. Architecture Summary (End-to-End)

1. **Client (Web & Android):** React 19 + TypeScript + Three.js (`@react-three/fiber` / `drei`, WebGPU with automatic WebGL fallback) packaged for Android via Capacitor 9.
2. **Backend API (FastAPI + SQLite):** Owner TOTP/JWT auth, rate-limited async job submission (`POST /api/jobs`, `POST /api/jobs/image`), job polling (`GET /api/jobs/{id}`), asset storage (local + optional Cloudflare R2), and `.glb` download (`GET /api/assets/{id}/download`).
3. **Generative 3D Pipeline (Hugging Face ZeroGPU Space):** `gpu-space/app.py` runs OpenAI Shap-E (`text300M` for text-to-3D, `image300M` for image-to-3D) and exports `.glb`.
4. **Mesh Validation & QA (`backend/app/services/`):** `mesh_validation.py` + `asset_quality.py` compute vertex/face counts, watertightness, face winding, connected components, bounding dimensions, heuristic quality score (`0–100`), warnings, and recommendations.
5. **USB-Paired Android Pilot (`scripts/android_usb.py`):** Generates a local ECDSA TLS cert for `127.0.0.1:8843`, embeds only the public cert in `com.polygen.studio.usb`, forwards `adb reverse tcp:8843 tcp:8843`, and serves FastAPI over HTTPS.

---

## 2. 5-Minute Live Demo Flow

- **0:00–1:00 — Web Studio (`http://127.0.0.1:5173`):**
  - Sign in privately before sharing screen. Show Create view (Text-to-3D & Image-to-3D modes) and interactive 3D preview (orbit, zoom, wireframe toggle, reset view).
- **1:00–2:30 — Generation + Fallback Plan:**
  - Submit one concrete prompt (e.g., `"A red ceramic mug with one round handle"`).
  - **If ZeroGPU hits quota/cold start:** immediately switch to **Library**, open a pre-generated verified `.glb` (e.g. `0371905e-fff3-4102-a4c4-ad1d653877aa.glb`, 876 KB, or `daffa932-91c6-4f23-bfc5-c2b860e34c73.glb`, 990 KB), inspect mesh counts/watertightness/warnings, and click **Download GLB**.
- **2:30–3:30 — Foundry Tab:**
  - Show saved experiment runs and metrics in Foundry; clarify that local tabular training runs on the CPU worker (`worker/demo_tabular.py`), distinct from 3D ZeroGPU inference.
- **3:30–5:00 — USB-Connected Android App (`com.polygen.studio.usb`):**
  - Show the live app on Samsung Galaxy M14 (`RZCW71381WW`) connected via `adb reverse tcp:8843 tcp:8843` to `https://127.0.0.1:8843/api`, orbit a 3D model on-device, and explain the certificate-pinned USB tunnel.

---

## 3. Verified Test & Build Results (Dec 25, 2026)

| Check | Result | Details |
| :--- | :--- | :--- |
| Backend `pytest tests -q` | **PASS** | `160 passed in 79.62s` |
| Frontend `npm test` (Vitest) | **PASS** | `8 test files, 45 passed` |
| Frontend `npm run build` (`tsc -b && vite build`) | **PASS** | Built `dist/` in `55.80s` |
| Android USB `gradlew :app:assembleDebug -PpolygenUsb` | **PASS** | `5,806,899` bytes (`54s`), `apksigner verify` OK |
| USB Device Install & Launch (`RZCW71381WW`) | **PASS** | `adb install -r` Success, `PID 11717`, `USB_API_CHECK_OK` |
| Live Web + Backend Health | **PASS** | `127.0.0.1:8000/api/health` -> `ok`, `127.0.0.1:5173/api/health` -> `ok` |

---

## 4. Top 10 Reviewer Viva Q&A

1. **Why did `PolyGen CI / backend` fail on `8985f09` / `b250be4` and how was it fixed?**  
   Test isolation/timing issues (timeout test hitting `/health` and TOTP authenticator replay window collisions). Fixed in `24e0857` (slow-route timeout test) and `da09706` (consecutive TOTP intervals); all 160 backend tests now pass.
2. **Why did Android CI fail on `b363987` and `4beff99`?**  
   `gradle.properties` allocated only `-Xmx512m` for Gradle/AGP 9.4.1 (we raised it to `-Xmx2048m -XX:MaxMetaspaceSize=512m`), and `4beff99` invoked a nonexistent `:app:testPilotUnitTest` task (fixed in `cd0bc97` to `:app:assemblePilot`).
3. **Which branch is closest to a working USB-connected Android pilot?**  
   `main` (`98dcd5e` / `origin/main` `ba63ac8`) has the working USB-paired APK (`scripts/android_usb.py` + `src/usb`), while `origin/release/usb-optimized-pilot` (`cd0bc97`) adds the minified `pilot` buildType and hash-based tab navigation.
4. **Why use async job submission + polling instead of synchronous HTTP for 3D generation?**  
   Shap-E inference on ZeroGPU takes 30–120+ seconds and would hit HTTP/proxy timeouts. `POST /api/jobs` returns HTTP `202` immediately and runs inference in `BackgroundTasks`, while the client polls `GET /api/jobs/{id}`.
5. **Why `.glb` instead of `.obj`?**  
   `.glb` (binary glTF 2.0) bundles geometry, normals, vertex colors/materials, and transforms in one compact binary file, loads natively in Three.js `GLTFLoader`, and avoids separate `.mtl`/texture files.
6. **How does PolyGen prevent path-traversal and malicious uploads?**  
   `image_validation.py` validates magic bytes/MIME and size (`<=10 MB`), and `storage.py` enforces `Path(filename).name == filename` and `.resolve()` within `STORAGE_DIR`.
7. **Is Stable Diffusion + ControlNet UV/PBR texturing live?**  
   No — Shap-E (`text300M` / `image300M`) outputs vertex-colored triangle meshes exported to `.glb`; there is no live ControlNet PBR texture-baking stage.
8. **What does the Mesh Quality Report check?**  
   `asset_quality.py` runs deterministic `trimesh`/`scipy` topology checks: vertex/face counts, watertightness, face-winding consistency, connected components, bounding dimensions, and conservative warnings/score (`0–100`).
9. **How does the Android app talk to the local backend without cleartext HTTP or dead LAN IPs?**  
   `adb reverse tcp:8843 tcp:8843` tunnels phone loopback `127.0.0.1:8843` to the PC over USB, using HTTPS with a per-PC ECDSA cert (`usb_host.pem`) trusted only in the `usb` debug build.
10. **What happens if WebGPU isn't supported on a browser or Android WebView?**  
    `GPURenderer.ts` / `Scene.tsx` automatically falls back to WebGL and handles context loss cleanly.
