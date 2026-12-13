"""Verified artifact registry for Cloudflare R2 and local serving trees.

The API never trusts a client-supplied object URI as proof of storage. A worker
requests a scoped, short-lived presigned PUT, uploads bytes, then asks the API to
stream the stored object and verify its actual SHA-256 and size.
"""
import hashlib
import re
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

from app.core.config import DATABASE_PATH, FOUNDRY_LOCAL, FOUNDRY_LOCAL_TREES, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_ENDPOINT, R2_BUCKET
from app.core.sqlite import connect_database

MAX_ARTIFACT_BYTES = 512 * 1024 * 1024
MAX_SERVING_TREE_BYTES = 1024 * 1024
SERVING_TREE_FILENAME = "served-tree.json"
PRESIGNED_UPLOAD_TTL_SECONDS = 600
SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
ALLOWED_SUFFIXES = {
    ".joblib", ".pkl", ".pt", ".pth", ".safetensors", ".onnx",
    ".bin", ".json", ".zip", ".glb", ".gltf", ".npz",
}


def _now():
    return datetime.now(timezone.utc).isoformat()


def _connect():
    con = connect_database(DATABASE_PATH)
    con.execute("""
        CREATE TABLE IF NOT EXISTS foundry_artifacts (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            run_id TEXT NOT NULL,
            worker_id TEXT NOT NULL,
            storage_provider TEXT NOT NULL,
            storage_key TEXT NOT NULL UNIQUE,
            filename TEXT NOT NULL,
            content_type TEXT NOT NULL,
            expected_sha256 TEXT NOT NULL,
            expected_size_bytes INTEGER NOT NULL,
            verified_sha256 TEXT,
            verified_size_bytes INTEGER,
            status TEXT NOT NULL CHECK(status IN ('pending','verified','rejected')),
            created_at TEXT NOT NULL,
            verified_at TEXT
        )
    """)
    con.execute("CREATE INDEX IF NOT EXISTS idx_foundry_artifacts_run ON foundry_artifacts(run_id, created_at)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_foundry_artifacts_project ON foundry_artifacts(project_id, created_at)")
    con.execute("""
        CREATE TABLE IF NOT EXISTS foundry_local_artifact_bytes (
            artifact_id TEXT PRIMARY KEY,
            content BLOB NOT NULL
        )
    """)
    return con


@contextmanager
def _connection():
    con = _connect()
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def _r2_client():
    if not (R2_ACCESS_KEY_ID and R2_SECRET_ACCESS_KEY and R2_ENDPOINT and R2_BUCKET):
        raise RuntimeError("Cloudflare R2 artifact storage is not configured")
    import boto3
    return boto3.client(
        "s3",
        endpoint_url=R2_ENDPOINT,
        aws_access_key_id=R2_ACCESS_KEY_ID,
        aws_secret_access_key=R2_SECRET_ACCESS_KEY,
        region_name="auto",
    )


def _safe_filename(filename):
    candidate = Path(str(filename or "")).name.strip()
    if not candidate or candidate in {".", ".."} or len(candidate) > 180:
        raise ValueError("Artifact filename must contain 1 to 180 characters")
    suffix = Path(candidate).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise ValueError("Unsupported artifact file extension")
    return candidate


def _safe_record(row):
    if row is None:
        return None
    item = dict(row)
    prefix = "polygen-local://" if item["storage_provider"] == "sqlite" else f"r2://{R2_BUCKET}/"
    item["uri"] = prefix + item["storage_key"]
    return item


def create_upload(project_id, run_id, worker_id, filename, content_type, sha256, size_bytes):
    if not isinstance(sha256, str) or not SHA256_RE.fullmatch(sha256.lower()):
        raise ValueError("Artifact SHA-256 must be a 64-character hexadecimal digest")
    if isinstance(size_bytes, bool) or not isinstance(size_bytes, int) or not 1 <= size_bytes <= MAX_ARTIFACT_BYTES:
        raise ValueError(f"Artifact size must be between 1 and {MAX_ARTIFACT_BYTES} bytes")
    filename = _safe_filename(filename)
    content_type = (content_type or "application/octet-stream").strip().lower()
    if len(content_type) > 120 or "/" not in content_type or any(ch in content_type for ch in "\r\n"):
        raise ValueError("Invalid artifact content type")

    artifact_id = str(uuid.uuid4())
    storage_key = f"foundry-artifacts/{project_id}/{run_id}/{artifact_id}/{filename}"
    normalized_hash = sha256.lower()
    use_local_storage = (FOUNDRY_LOCAL_TREES and filename == SERVING_TREE_FILENAME) or (
        FOUNDRY_LOCAL and filename in {SERVING_TREE_FILENAME, "model.joblib"}
    )
    if use_local_storage:
        if filename == SERVING_TREE_FILENAME and size_bytes > MAX_SERVING_TREE_BYTES:
            raise ValueError("A local serving tree must be at most 1 MiB")
        if size_bytes > 16 * 1024 * 1024:
            raise ValueError("A local model must be at most 16 MiB")
        upload_url = None
    else:
        upload_url = _r2_client().generate_presigned_url(
            "put_object",
            Params={
                "Bucket": R2_BUCKET,
                "Key": storage_key,
                "ContentType": content_type,
                "Metadata": {"sha256": normalized_hash},
            },
            ExpiresIn=PRESIGNED_UPLOAD_TTL_SECONDS,
        )
    created_at = _now()
    with _connection() as con:
        con.execute(
            """INSERT INTO foundry_artifacts(
                id, project_id, run_id, worker_id, storage_provider, storage_key,
                filename, content_type, expected_sha256, expected_size_bytes,
                status, created_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (artifact_id, project_id, run_id, worker_id, "sqlite" if use_local_storage else "cloudflare_r2", storage_key,
             filename, content_type, normalized_hash, size_bytes, "pending", created_at),
        )
        row = con.execute("SELECT * FROM foundry_artifacts WHERE id=?", (artifact_id,)).fetchone()
    return {
        "artifact": _safe_record(row),
        "upload_url": upload_url,
        "upload_headers": {
            "Content-Type": content_type,
            "x-amz-meta-sha256": normalized_hash,
        },
        "expires_in": None if use_local_storage else PRESIGNED_UPLOAD_TTL_SECONDS,
    }


def _get_upload(project_id, run_id, artifact_id, worker_id):
    with _connection() as con:
        row = con.execute(
            "SELECT * FROM foundry_artifacts WHERE id=? AND run_id=? AND project_id=? AND worker_id=?",
            (artifact_id, run_id, project_id, worker_id),
        ).fetchone()
    if row is None:
        raise LookupError("Artifact upload record not found")
    return row


def local_upload_size(project_id, run_id, artifact_id, worker_id):
    row = _get_upload(project_id, run_id, artifact_id, worker_id)
    if row["storage_provider"] != "sqlite" or row["status"] not in {"pending", "verified"}:
        raise ValueError("Artifact is not eligible for local upload")
    return row["expected_size_bytes"]


def store_local_upload(project_id, run_id, artifact_id, worker_id, content):
    row = _get_upload(project_id, run_id, artifact_id, worker_id)
    if row["storage_provider"] != "sqlite" or row["status"] not in {"pending", "verified"}:
        raise ValueError("Artifact is not eligible for local upload")
    if len(content) != row["expected_size_bytes"] or hashlib.sha256(content).hexdigest() != row["expected_sha256"]:
        raise ValueError("Uploaded artifact failed SHA-256 or size verification")
    with _connection() as con:
        con.execute(
            """INSERT INTO foundry_local_artifact_bytes (artifact_id, content)
               SELECT id, ? FROM foundry_artifacts WHERE id=? AND status IN ('pending','verified')
               ON CONFLICT(artifact_id) DO NOTHING""",
            (content, artifact_id),
        )


def open_artifact(artifact):
    if artifact["storage_provider"] == "sqlite":
        with _connection() as con:
            row = con.execute(
                "SELECT content FROM foundry_local_artifact_bytes WHERE artifact_id=?", (artifact["id"],),
            ).fetchone()
        if row is None:
            raise FileNotFoundError("Uploaded artifact was not found in SQLite")
        return BytesIO(row["content"])
    return _r2_client().get_object(Bucket=R2_BUCKET, Key=artifact["storage_key"])["Body"]


def verify_upload(project_id, run_id, artifact_id, worker_id):
    row = _get_upload(project_id, run_id, artifact_id, worker_id)
    if row["status"] not in {"pending", "verified"}:
        raise ValueError("Artifact upload is not eligible for verification")

    if row["storage_provider"] == "cloudflare_r2":
        client = _r2_client()
        try:
            head = client.head_object(Bucket=R2_BUCKET, Key=row["storage_key"])
        except Exception as exc:
            raise FileNotFoundError("Uploaded artifact was not found in R2") from exc

        actual_size = int(head.get("ContentLength", -1))
        metadata_hash = (head.get("Metadata") or {}).get("sha256", "").lower()
        if actual_size != row["expected_size_bytes"] or metadata_hash != row["expected_sha256"]:
            with _connection() as con:
                con.execute(
                    "UPDATE foundry_artifacts SET status='rejected' WHERE id=? AND status IN ('pending','verified')",
                    (artifact_id,),
                )
            raise ValueError("Uploaded artifact size or signed SHA-256 metadata did not match the upload request")
        body = client.get_object(Bucket=R2_BUCKET, Key=row["storage_key"])["Body"]
    else:
        body = open_artifact(row)

    digest = hashlib.sha256()
    verified_size = 0
    try:
        while True:
            chunk = body.read(1024 * 1024)
            if not chunk:
                break
            verified_size += len(chunk)
            if verified_size > MAX_ARTIFACT_BYTES:
                raise ValueError("Artifact exceeds the maximum verified size")
            digest.update(chunk)
    finally:
        body.close()

    actual_hash = digest.hexdigest()
    if verified_size != row["expected_size_bytes"] or actual_hash != row["expected_sha256"]:
        with _connection() as con:
            con.execute(
                "UPDATE foundry_artifacts SET status='rejected', verified_sha256=?, verified_size_bytes=? WHERE id=?",
                (actual_hash, verified_size, artifact_id),
            )
        raise ValueError("Artifact content failed SHA-256 or size verification")

    verified_at = _now()
    with _connection() as con:
        con.execute(
            """UPDATE foundry_artifacts
               SET status='verified', verified_sha256=?, verified_size_bytes=?, verified_at=?
               WHERE id=? AND status='pending'""",
            (actual_hash, verified_size, verified_at, artifact_id),
        )
        verified = con.execute("SELECT * FROM foundry_artifacts WHERE id=?", (artifact_id,)).fetchone()
    return _safe_record(verified)


def get_verified_artifact(run_id, artifact_id):
    with _connection() as con:
        row = con.execute(
            "SELECT * FROM foundry_artifacts WHERE id=? AND run_id=? AND status='verified'",
            (artifact_id, run_id),
        ).fetchone()
    return _safe_record(row)


def list_run_artifacts(run_id):
    with _connection() as con:
        rows = con.execute(
            "SELECT * FROM foundry_artifacts WHERE run_id=? ORDER BY created_at, id",
            (run_id,),
        ).fetchall()
    return [_safe_record(row) for row in rows]
