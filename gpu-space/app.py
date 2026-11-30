import tempfile
import uuid
from pathlib import Path

import spaces
import gradio as gr
import torch
import trimesh
from shap_e.diffusion.sample import sample_latents
from shap_e.diffusion.gaussian_diffusion import diffusion_from_config
from shap_e.models.download import load_model, load_config
from shap_e.util.notebooks import decode_latent_mesh

DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")
# Load checkpoints once per Space process. ZeroGPU virtualizes CUDA outside decorated calls.
XM = load_model("transmitter", device=DEVICE)
MODEL = load_model("text300M", device=DEVICE)
DIFFUSION = diffusion_from_config(load_config("diffusion"))

@spaces.GPU(duration=120)
def generate(prompt: str) -> str:
    """Generate a GLB 3D asset from a natural-language text prompt."""
    prompt = (prompt or "").strip()
    if len(prompt) < 8 or len(prompt) > 600:
        raise gr.Error("Prompt must contain 8â€“600 characters.")
    with torch.inference_mode():
        latents = sample_latents(
            batch_size=1, model=MODEL, diffusion=DIFFUSION, guidance_scale=15.0,
            model_kwargs={"texts": [prompt]}, progress=False, clip_denoised=True,
            use_fp16=True, use_karras=True, karras_steps=48, sigma_min=1e-3,
            sigma_max=160, s_churn=0,
        )
        mesh = decode_latent_mesh(XM, latents[0]).tri_mesh()
    output_dir = Path(tempfile.gettempdir()) / "polygen_outputs"
    output_dir.mkdir(parents=True, exist_ok=True)
    ply_path = output_dir / f"{uuid.uuid4().hex}.ply"
    glb_path = ply_path.with_suffix(".glb")
    with ply_path.open("wb") as ply_file:
        mesh.write_ply(ply_file)
    loaded = trimesh.load(str(ply_path), force="mesh")
    if loaded.is_empty:
        raise gr.Error("The model produced an empty mesh. Try a more concrete prompt.")
    loaded.export(str(glb_path), file_type="glb")
    ply_path.unlink(missing_ok=True)
    return str(glb_path)

with gr.Blocks(title="PolyGen GPU Worker") as demo:
    gr.Markdown("# PolyGen Â· Text-to-3D GPU Worker\nOpenAI Shap-E Â· Hugging Face ZeroGPU")
    prompt = gr.Textbox(label="Describe a 3D asset", lines=3, max_lines=5, placeholder="A stylized low-poly red fox figurine...")
    output = gr.File(label="Generated GLB asset")
    run = gr.Button("Generate 3D model", variant="primary")
    run.click(generate, inputs=prompt, outputs=output, api_name="generate")
    gr.Examples([["A small low-poly robot with rounded edges and a glossy teal finish"], ["A medieval stone treasure chest with iron bands"]], inputs=prompt)

demo.queue(default_concurrency_limit=1).launch()

