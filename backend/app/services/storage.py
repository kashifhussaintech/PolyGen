from pathlib import Path
from shutil import copyfile
from uuid import uuid4
from app.core.config import STORAGE_DIR, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_ENDPOINT, R2_BUCKET
from app.services.mesh_validation import load_validated_meshes
from app.services.asset_quality import analyze_asset_quality

def save_generated_file(source_path: str, original_name: str, user_id: str | None = None) -> dict:
    source = Path(source_path)
    if not source.is_file():
        raise FileNotFoundError("GPU provider returned a missing asset file")
    suffix = source.suffix.lower()
    if suffix not in {".glb", ".gltf", ".ply", ".obj"}:
        raise ValueError(f"Unsupported generated asset format: {suffix}")

    mesh_validation, meshes = load_validated_meshes(source)

    try:
        quality_report = analyze_asset_quality(source, meshes=meshes)
    except Exception as exc:
        quality_report = {
            "available": False,
            "error": type(exc).__name__,
            "message": "Geometry quality analysis was unavailable; asset validation was not affected.",
        }

    asset_id = str(uuid4())
    safe_name = f"{asset_id}{suffix}"
    destination = STORAGE_DIR / safe_name
    destination.parent.mkdir(parents=True, exist_ok=True)
    copyfile(source, destination)
    result = {"id": asset_id, "name": Path(original_name).stem[:80] or "Generated asset",
              "filename": safe_name, "format": suffix[1:].upper(),
              "size_bytes": destination.stat().st_size, "storage": "local", "object_key": None,
              "mesh_validation": mesh_validation, "quality_report": quality_report, "user_id": user_id}
    if R2_ACCESS_KEY_ID and R2_SECRET_ACCESS_KEY and R2_ENDPOINT:
        try:
            import boto3
            client = boto3.client("s3", endpoint_url=R2_ENDPOINT,
                aws_access_key_id=R2_ACCESS_KEY_ID, aws_secret_access_key=R2_SECRET_ACCESS_KEY,
                region_name="auto")
            key = f"assets/{safe_name}"
            client.upload_file(str(destination), R2_BUCKET, key, ExtraArgs={"ContentType": "model/gltf-binary" if suffix == ".glb" else "application/octet-stream"})
            result.update({"storage": "cloudflare_r2", "object_key": key})
            destination.unlink(missing_ok=True)
        except Exception as exc:
            # Keep the local copy if cloud upload is not configured or temporarily unavailable.
            result["storage_warning"] = f"R2 upload failed; retained local copy: {type(exc).__name__}"
    return result

def get_asset_path(filename: str) -> Path:
    # Prevent path traversal; only simple basenames are accepted.
    if Path(filename).name != filename:
        raise ValueError("Invalid asset filename")
    path = (STORAGE_DIR / filename).resolve()
    if path.parent != STORAGE_DIR or not path.is_file():
        raise FileNotFoundError(filename)
    return path


def open_cloud_asset(object_key: str):
    if not (R2_ACCESS_KEY_ID and R2_SECRET_ACCESS_KEY and R2_ENDPOINT):
        raise RuntimeError("Cloudflare R2 is not configured")
    import boto3
    client = boto3.client("s3", endpoint_url=R2_ENDPOINT,
        aws_access_key_id=R2_ACCESS_KEY_ID, aws_secret_access_key=R2_SECRET_ACCESS_KEY,
        region_name="auto")
    return client.get_object(Bucket=R2_BUCKET, Key=object_key)["Body"]
