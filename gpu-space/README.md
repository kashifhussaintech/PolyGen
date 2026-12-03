---
title: PolyGen Shap-E GPU Worker
emoji: 🧊
colorFrom: purple
colorTo: indigo
sdk: gradio
sdk_version: 5.20.0
app_file: app.py
pinned: false
---

PolyGen text- and image-to-3D worker using OpenAI Shap-E (`text300M` and `image300M`) on Hugging Face ZeroGPU. Select ZeroGPU hardware in Space Settings. Free accounts currently receive a limited daily GPU quota; this is not an always-on inference service. The Gradio API exposes `/generate` for text prompts and `/generate_from_image` for reference-image uploads.
