# PolyGen Architecture

```text
React + React Three Fiber UI
          | /api
FastAPI API + SQLite job state
          | background orchestration
Hugging Face Gradio Space client
          |
ZeroGPU worker (OpenAI Shap-E text-conditioned model)
          |
PLY mesh -> Trimesh validation/conversion -> GLB
          |
Cloudflare R2 (optional) / local development storage
```

The laptop runs only the UI, API, metadata database, and small file operations. Heavy inference is delegated to a separately hosted Hugging Face ZeroGPU Space. R2 stores generated assets when configured. The GPU provider is asynchronous from the UI's perspective and job states are persisted in SQLite.

## Resource and quota reality
The Hugging Face free GPU quota is limited and can queue or reject requests after quota exhaustion. It is suitable for demonstrations and low-volume experiments, not guaranteed continuous production. The worker is a real Shap-E inference implementation but must pass a live Space GPU smoke test before claiming end-to-end cloud generation is operational.
