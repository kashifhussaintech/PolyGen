from pathlib import Path
from huggingface_hub import HfApi

PROJECT_ROOT = Path(__file__).resolve().parent
SPACE_DIR = PROJECT_ROOT / "gpu-space"
SPACE_ID = "kashif7781/polygen-3d-generator"

def main():
    print("===== POLYGEN GPU SPACE DEPLOYMENT =====", flush=True)

    if not SPACE_DIR.is_dir():
        raise SystemExit(f"GPU Space directory not found: {SPACE_DIR}")

    for filename in ["app.py", "README.md", "requirements.txt"]:
        path = SPACE_DIR / filename
        if not path.is_file():
            raise SystemExit(f"Required file missing: {filename}")
        print(f"[OK] {filename}", flush=True)

    app_source = (SPACE_DIR / "app.py").read_text(encoding="utf-8")

    markers = [
        "def generate(",
        "def generate_from_image(",
        'api_name="generate"',
        'api_name="generate_from_image"',
    ]

    for marker in markers:
        if marker not in app_source:
            raise SystemExit(f"Verification failed: {marker}")

    print("[OK] Text-to-3D and image-to-3D code found.", flush=True)

    api = HfApi()

    try:
        identity = api.whoami()
        print(f"[OK] Hugging Face account: {identity.get('name')}", flush=True)
    except Exception as exc:
        raise SystemExit(
            f"Authentication failed: {type(exc).__name__}. "
            "Run hf auth login and retry."
        )

    print(f"Uploading only gpu-space to {SPACE_ID}...", flush=True)

    result = api.upload_folder(
        repo_id=SPACE_ID,
        repo_type="space",
        folder_path=str(SPACE_DIR),
        path_in_repo="",
        commit_message="Deploy PolyGen text-to-3D and image-to-3D worker",
        ignore_patterns=["*.backup*", "*.pyc", "__pycache__/**"],
    )

    print("\n===== UPLOAD COMPLETE =====", flush=True)
    print(result, flush=True)
    print("Wait for the Hugging Face Space to rebuild.")

if __name__ == "__main__":
    main()
