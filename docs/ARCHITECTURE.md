# PolyGen Architecture

## Architecture principles

- Keep PolyGen independent from OmniSight.
- Keep the Windows laptop lightweight: frontend, API, SQLite metadata, job orchestration, and browser rendering only.
- Run heavy model inference on remote GPU workers; never require local downloads of large 3D model weights.
- Use provider adapters so models can be added, replaced, or disabled without rewriting the API or UI.
- Normalize generated deliverables to GLB/glTF wherever the model supports mesh export.
- Treat free GPU capacity as best-effort: quotas, queueing, cold starts, and provider availability must be visible to users.

## Target architecture

```text
React + TypeScript + React Three Fiber / Three.js
  |  prompt / image upload / job status / GLB viewer
  v
FastAPI API
  |-- auth, validation, rate limits (before public deployment)
  |-- SQLite job + asset metadata
  |-- model registry and provider selection
  |-- background orchestration, retries, timeouts, quota-aware queue
  v
Provider adapter interface
  |-- Shap-E adapter (implemented baseline)
  |-- TRELLIS adapter (planned; cloud GPU)
  |-- TripoSR adapter (planned; image-to-3D)
  |-- Hunyuan3D adapter (research candidate; licence/compute review)
  v
Remote GPU worker(s), e.g. Hugging Face Spaces
  |  model inference / mesh decode / GLB conversion
  v
Asset processing pipeline
  |-- mesh validation and bounds checks (Trimesh)
  |-- GLB/glTF normalization
  |-- optional mesh decimation and geometry optimization
  |-- optional Draco / Meshopt compression where viewer compatibility permits
  |-- texture optimization and thumbnail generation
  v
Cloudflare R2 (optional) / local development storage
  |
  v
Browser-side 3D rendering (React Three Fiber / Three.js)
  |-- lazy asset loading
  |-- orbit / zoom / inspect
  |-- LOD or simplified previews for large assets
  |-- download/export GLB
```

## Execution boundaries

### Local laptop

The laptop runs:
- React/Vite development server and browser UI.
- FastAPI and SQLite job/asset metadata.
- Lightweight request validation, orchestration, and file bookkeeping.
- Browser-based Three.js rendering of returned GLB assets, subject to the laptop's browser/WebGL capabilities.

The laptop does **not** run Shap-E, TRELLIS, Hunyuan3D, or other heavy generative inference. Browser rendering is separate from AI inference: the browser renders the completed asset and does not need to load the generation model.

### Remote GPU

Remote workers run the model weights, inference, mesh decoding, and model-specific conversion. Each worker exposes a stable job/predict contract through its provider adapter. The API records provider, model/version, prompt or input metadata, job state, timings, and output asset references.

## Model roadmap and status

| Model | Capability | Status | Execution / notes |
|---|---|---|---|
| OpenAI Shap-E | Text-to-3D | Implemented baseline; live cloud smoke test pending | Existing Hugging Face Gradio Space / ZeroGPU worker; PLY to GLB via Trimesh |
| Microsoft TRELLIS family | Text- and image-conditioned 3D generation, depending on checkpoint | Planned evaluation; not integrated | Remote Linux NVIDIA GPU only. Official repository documents at least 16 GB GPU memory for TRELLIS 1 and recommends image conditioning for quality. Validate the exact checkpoint, Space, dependencies, output format, and quota before implementing an adapter |
| TripoSR | Image-to-3D | Planned | Separate image-input workflow and remote GPU worker; not a text-to-3D replacement |
| Tencent Hunyuan3D | 3D shape / texture generation, depending on version | Research candidate | Do not integrate until exact model version, licence terms, regional/commercial restrictions, hardware needs, and hosted deployment are reviewed |
| Additional providers | Text-to-3D or image-to-3D | Future candidates | Add only after quality, licence, API, compute, and free-tier feasibility checks |

Model status labels are architectural plans, not claims that these models are already deployed. Shap-E remains the only currently integrated generation model until each additional adapter passes its own integration and real inference tests.

## Unified provider contract

Each model adapter should implement a common interface for:
- capability declaration (text-to-3D, image-to-3D, or both);
- input validation and model-specific prompt/image preparation;
- submit generation and return a PolyGen job identifier;
- poll or receive completion/failure status;
- return a normalized asset reference and model metadata;
- expose provider errors, queue state, timeout, and quota information.

The orchestration layer chooses an enabled provider based on requested capability, configured availability, and policy. It must not silently switch to a paid provider. If a free provider is unavailable or out of quota, return a clear queued/unavailable state and offer an explicit retry or alternative.

## Asset and rendering pipeline

- Prefer GLB as the delivery format for the interactive viewer and downloads.
- Validate that outputs are non-empty, loadable meshes with sane bounds before publishing an asset.
- Preserve the original generated asset; create optimized derivatives separately.
- Apply mesh decimation, texture resizing/compression, and Draco/Meshopt only as configurable post-processing steps and validate that the viewer can load the result.
- Generate lightweight thumbnails/previews and lazy-load full-resolution GLB assets.
- Add LOD/simplified previews for large scenes when useful; do not degrade the downloadable original.
- Keep browser rendering independent of GPU inference. Performance depends on the user's graphics hardware, asset polygon count, texture size, and browser WebGL support.

## Storage

Cloudflare R2 is optional object storage for generated GLB files and derivatives. Local disk remains the development fallback. SQLite stores job state and asset metadata, not large binary assets. Use stable asset IDs and signed/controlled download URLs when storage is remote.

## Reliability, safety, and observability

- Persist job states and timestamps: queued, running, succeeded, failed, and cancelled where supported.
- Track provider/model/version, queue wait, inference duration, processing duration, output size, and failure reason.
- Apply request size limits, prompt/image validation, timeouts, bounded retries, and per-user quotas before public deployment.
- Do not expose the API publicly without authentication, rate limiting, storage access controls, and signed download URLs.
- Never commit HF tokens, R2 keys, or other secrets.
- Show free-tier quota and queue limitations honestly; free GPU is best-effort and is not unlimited production capacity.

## Delivery phases

1. **Stabilize Shap-E:** verify the deployed Space, real GPU inference, PLY-to-GLB conversion, backend adapter, storage, and frontend preview end to end.
2. **Formalize model registry:** add capability metadata and a common provider contract without changing the working Shap-E path.
3. **Evaluate TRELLIS:** validate an available remote deployment and compare quality, latency, output, licence, and quota before integrating.
4. **Add image-to-3D:** implement image upload and a TripoSR remote worker as a distinct workflow.
5. **Optimize assets and viewer:** thumbnails, lazy loading, geometry/texture optimization, optional compression, and LOD.
6. **Evaluate Hunyuan3D and further models:** proceed only after licence, region, compute, and hosted availability checks.
7. **Production hardening:** authentication, quotas, signed storage URLs, monitoring, and repeatable integration tests.

## Current implementation boundary

The current repository implements the React/Three.js frontend, FastAPI backend, SQLite jobs/assets, Shap-E Hugging Face Gradio adapter/worker, Trimesh conversion, and optional R2/local storage. The additional models, model registry expansion, image upload workflow, and rendering optimizations above are planned architecture until implemented and tested.

## Resource and quota reality

Hugging Face free ZeroGPU has a limited daily allowance and queueing; it is not unlimited or guaranteed production compute. TRELLIS' official repository documents Linux as the tested environment and at least 16 GB NVIDIA GPU memory for TRELLIS 1. This is why TRELLIS and other heavy models belong on suitable remote GPU workers, not the user's laptop. A real GPU smoke test is required after deploying each worker before claiming end-to-end generation is operational.
