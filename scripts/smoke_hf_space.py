"""Live smoke test for the deployed PolyGen Hugging Face Space.

Usage (from repo root, backend deps installed):
    POLYGEN_HF_SPACE_ID=your-account/your-space \
    python scripts/smoke_hf_space.py [--image path/to/reference.png]

Runs text-to-3D always, and image-to-3D when --image is given. Validates
that each result is a real GLB file (magic header + non-trivial size) and
prints timing. Exits non-zero on any failure. Never prints tokens.
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.core.config import HF_SPACE_ID  # noqa: E402
from app.providers.huggingface_space import HuggingFaceSpaceProvider  # noqa: E402


def check_glb(label: str, path: str, started: float) -> None:
    data = Path(path).read_bytes()
    elapsed = time.perf_counter() - started
    if data[:4] != b"glTF":
        raise SystemExit(f"{label}: result is not a GLB file ({path})")
    if len(data) < 1024:
        raise SystemExit(f"{label}: GLB suspiciously small ({len(data)} bytes)")
    print(f"{label}: OK  {len(data)} bytes  {elapsed:.1f}s  {path}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", help="Reference image for image-to-3D smoke test")
    parser.add_argument(
        "--prompt",
        default="A stylized low-poly red ceramic mug with a rounded handle",
        help="Text prompt for text-to-3D smoke test",
    )
    args = parser.parse_args()

    if not HF_SPACE_ID:
        raise SystemExit(
            "POLYGEN_HF_SPACE_ID is not set. Deploy gpu-space/ as a ZeroGPU "
            "Space first, then set POLYGEN_HF_SPACE_ID=your-account/your-space."
        )
    print(f"Space: {HF_SPACE_ID}")
    provider = HuggingFaceSpaceProvider()

    started = time.perf_counter()
    check_glb("text-to-3D", provider.generate(args.prompt), started)

    if args.image:
        started = time.perf_counter()
        check_glb("image-to-3D", provider.generate_from_image(args.image), started)

    print("Smoke test passed.")


if __name__ == "__main__":
    main()
