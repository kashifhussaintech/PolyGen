import tempfile
import time
import uuid
from pathlib import Path

# PolyGen compatibility fix for boolean JSON Schema values in Gradio 5.20.
import gradio_client.utils as gradio_client_utils

_original_get_type = gradio_client_utils.get_type

def _polygen_get_type(schema):
    if isinstance(schema, bool):
        return "boolean"
    return _original_get_type(schema)

gradio_client_utils.get_type = _polygen_get_type

_original_json_schema_to_python_type = gradio_client_utils.json_schema_to_python_type

def _polygen_json_schema_to_python_type(schema):
    if isinstance(schema, bool):
        return "bool"
    return _original_json_schema_to_python_type(schema)

gradio_client_utils.json_schema_to_python_type = _polygen_json_schema_to_python_type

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
IMAGE_MODEL = load_model("image300M", device=DEVICE)
DIFFUSION = diffusion_from_config(load_config("diffusion"))


def _export_mesh_glb(mesh, empty_message: str) -> str:
    output_dir = Path(tempfile.gettempdir()) / "polygen_outputs"
    output_dir.mkdir(parents=True, exist_ok=True)
    ply_path = output_dir / f"{uuid.uuid4().hex}.ply"
    glb_path = ply_path.with_suffix(".glb")
    try:
        with ply_path.open("wb") as ply_file:
            mesh.write_ply(ply_file)
        loaded = trimesh.load(str(ply_path), force="mesh")
        if loaded.is_empty:
            raise gr.Error(empty_message)
        loaded.export(str(glb_path), file_type="glb")
        return str(glb_path)
    except Exception:
        glb_path.unlink(missing_ok=True)
        raise
    finally:
        ply_path.unlink(missing_ok=True)


@spaces.GPU(duration=120)
def generate(prompt: str) -> str:
    """Generate a GLB 3D asset from a natural-language text prompt."""
    prompt = (prompt or "").strip()
    if len(prompt) < 8 or len(prompt) > 600:
        raise gr.Error("Prompt must contain 8-600 characters.")
    with torch.inference_mode():
        latents = sample_latents(
            batch_size=1, model=MODEL, diffusion=DIFFUSION, guidance_scale=15.0,
            model_kwargs={"texts": [prompt]}, progress=False, clip_denoised=True,
            use_fp16=True, use_karras=True, karras_steps=48, sigma_min=1e-3,
            sigma_max=160, s_churn=0,
        )
        mesh = decode_latent_mesh(XM, latents[0]).tri_mesh()
    return _export_mesh_glb(mesh, "The model produced an empty mesh. Try a more concrete prompt.")


def generate_from_image(image_path: str) -> str:
    """Generate a GLB 3D asset from an uploaded reference image using Shap-E image300M."""
    if not image_path:
        raise gr.Error("Upload a reference image first.")
    source = Path(image_path)
    if not source.is_file():
        raise gr.Error("The uploaded reference image could not be read.")

    from shap_e.util.image_util import load_image

    try:
        image = load_image(str(source))
    except Exception as exc:
        raise gr.Error(f"Could not decode the reference image: {type(exc).__name__}") from exc

    mesh = _image_mesh(image)
    return _export_mesh_glb(mesh, "The model produced an empty mesh. Try a clearer subject image.")


@spaces.GPU(duration=120)
def _image_mesh(image):
    # tri_mesh() copies decoded tensors to CPU before returning to Gradio.
    cuda = DEVICE.type == "cuda"
    if cuda:
        torch.cuda.reset_peak_memory_stats(DEVICE)
    started = time.perf_counter()
    try:
        with torch.inference_mode():
            latents = sample_latents(
                batch_size=1, model=IMAGE_MODEL, diffusion=DIFFUSION, guidance_scale=3.0,
                model_kwargs={"images": [image]}, progress=False, clip_denoised=True,
                use_fp16=True, use_karras=True, karras_steps=48, sigma_min=1e-3,
                sigma_max=160, s_churn=0,
            )
            return decode_latent_mesh(XM, latents[0]).tri_mesh()
    finally:
        elapsed = time.perf_counter() - started
        peak = torch.cuda.max_memory_allocated(DEVICE) if cuda else None
        print(f"image steps=48 inference_s={elapsed:.3f} peak_cuda_allocated_bytes={peak}", flush=True)


with gr.Blocks(title="PolyGen GPU Worker") as demo:
    gr.Markdown("# PolyGen · Text + Image to 3D GPU Worker\nOpenAI Shap-E · Hugging Face ZeroGPU")
    with gr.Tab("Text-to-3D"):
        prompt = gr.Textbox(label="Describe a 3D asset", lines=3, max_lines=5, placeholder="A stylized low-poly red fox figurine...")
        output = gr.File(label="Generated GLB asset")
        run = gr.Button("Generate 3D model", variant="primary")
        run.click(generate, inputs=prompt, outputs=output, api_name="generate")
        gr.Examples([["A small low-poly robot with rounded edges and a glossy teal finish"], ["A medieval stone treasure chest with iron bands"]], inputs=prompt)
    with gr.Tab("Image-to-3D"):
        image = gr.Image(label="Reference image", type="filepath", image_mode="RGB")
        image_output = gr.File(label="Generated GLB asset")
        image_run = gr.Button("Generate 3D model from image", variant="primary")
        image_run.click(generate_from_image, inputs=image, outputs=image_output, api_name="generate_from_image")

demo.queue(default_concurrency_limit=1).launch()


