"""Persistent metadata foundation for PolyGen AI Model Foundry.

This module intentionally manages metadata only. Training and inference are
executed by separate workers/providers; creating a model record never claims
that a model has been trained.
"""
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import DATABASE_PATH

CATALOG = [
    {"id": "llm", "label": "Large language model", "task_types": ["text-generation", "text-classification", "embeddings"], "frameworks": ["pytorch", "transformers"], "description": "Language, chat, classification and embedding workflows."},
    {"id": "vision", "label": "Computer vision", "task_types": ["image-classification", "object-detection", "segmentation"], "frameworks": ["pytorch", "torchvision"], "description": "Image understanding and visual recognition workflows."},
    {"id": "image-generation", "label": "Image generation", "task_types": ["text-to-image", "image-to-image"], "frameworks": ["diffusers", "pytorch"], "description": "Diffusion-based image generation and transformation."},
    {"id": "audio", "label": "Audio and speech", "task_types": ["speech-to-text", "text-to-speech", "audio-classification"], "frameworks": ["pytorch", "transformers"], "description": "Speech, transcription and audio understanding."},
    {"id": "tabular", "label": "Tabular and predictive ML", "task_types": ["classification", "regression", "anomaly-detection"], "frameworks": ["scikit-learn", "pytorch"], "description": "Structured-data prediction and anomaly detection."},
    {"id": "3d", "label": "3D generative models", "task_types": ["text-to-3d", "image-to-3d", "3d-processing"], "frameworks": ["pytorch", "custom"], "description": "3D generation, reconstruction and asset processing."},
]
PROJECT_STATUSES = {"active", "archived"}
MODEL_STATUSES = {"draft", "configured", "training", "ready", "archived"}
TASK_TYPES = {task for item in CATALOG for task in item["task_types"]}
FRAMEWORKS = {"pytorch", "transformers", "torchvision", "diffusers", "scikit-learn", "custom"}


def _now():
    return datetime.now(timezone.utc).isoformat()


def _connect():
    path = Path(DATABASE_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript("""
        CREATE TABLE IF NOT EXISTS foundry_projects (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS foundry_models (
            id TEXT PRIMARY KEY,
            project_id TEXT,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            task_type TEXT NOT NULL,
            framework TEXT NOT NULL,
            base_model TEXT,
            lifecycle_status TEXT NOT NULL DEFAULT 'draft',
            configuration TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(project_id) REFERENCES foundry_projects(id)
        );
        CREATE INDEX IF NOT EXISTS idx_foundry_models_project ON foundry_models(project_id);
        CREATE INDEX IF NOT EXISTS idx_foundry_models_updated ON foundry_models(updated_at);
        CREATE TABLE IF NOT EXISTS foundry_model_versions (
            id TEXT PRIMARY KEY,
            model_id TEXT NOT NULL,
            version INTEGER NOT NULL,
            configuration TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            artifact_id TEXT,
            artifact_uri TEXT,
            source_run_id TEXT,
            metrics_json TEXT,
            UNIQUE(model_id, version),
            FOREIGN KEY(model_id) REFERENCES foundry_models(id)
        );
    """)
    version_columns = {row["name"] for row in con.execute("PRAGMA table_info(foundry_model_versions)").fetchall()}
    version_migrations = {
        "artifact_id": "TEXT",
        "artifact_uri": "TEXT",
        "source_run_id": "TEXT",
        "metrics_json": "TEXT",
    }
    for column, definition in version_migrations.items():
        if column not in version_columns:
            con.execute(f"ALTER TABLE foundry_model_versions ADD COLUMN {column} {definition}")
    con.execute("CREATE INDEX IF NOT EXISTS idx_foundry_versions_source_run ON foundry_model_versions(source_run_id)")
    return con


def _decode(row):
    if row is None:
        return None
    item = dict(row)
    if "configuration" in item:
        try:
            item["configuration"] = json.loads(item["configuration"])
        except (TypeError, json.JSONDecodeError):
            item["configuration"] = {}
    if "metrics_json" in item:
        raw_metrics = item.pop("metrics_json")
        try:
            item["metrics"] = json.loads(raw_metrics) if raw_metrics else None
        except (TypeError, json.JSONDecodeError):
            item["metrics"] = None
    return item


def catalog():
    return [dict(item) for item in CATALOG]


def create_project(name, description=""):
    name = name.strip()
    if not name:
        raise ValueError("Project name is required")
    if len(name) > 120 or len(description) > 2000:
        raise ValueError("Project name or description exceeds the allowed length")
    now, project_id = _now(), str(uuid.uuid4())
    with _connect() as con:
        con.execute(
            "INSERT INTO foundry_projects (id,name,description,status,created_at,updated_at) VALUES (?,?,?,?,?,?)",
            (project_id, name, description.strip(), "active", now, now),
        )
    return get_project(project_id)


def list_projects():
    with _connect() as con:
        rows = con.execute("SELECT * FROM foundry_projects ORDER BY updated_at DESC LIMIT 200").fetchall()
    return [dict(row) for row in rows]


def get_project(project_id):
    with _connect() as con:
        row = con.execute("SELECT * FROM foundry_projects WHERE id=?", (project_id,)).fetchone()
    return dict(row) if row else None


def create_model(*, name, task_type, framework, project_id=None, description="", base_model=None, configuration=None):
    name = name.strip()
    description = description.strip()
    if not name:
        raise ValueError("Model name is required")
    if len(name) > 120 or len(description) > 2000:
        raise ValueError("Model name or description exceeds the allowed length")
    if task_type not in TASK_TYPES:
        raise ValueError("Unsupported task type")
    if framework not in FRAMEWORKS:
        raise ValueError("Unsupported framework")
    if base_model is not None and len(base_model) > 300:
        raise ValueError("Base model identifier is too long")
    if project_id and not get_project(project_id):
        raise LookupError("Project not found")
    if configuration is None:
        configuration = {}
    if not isinstance(configuration, dict):
        raise ValueError("Configuration must be an object")
    encoded = json.dumps(configuration, separators=(",", ":"), sort_keys=True)
    if len(encoded) > 50000:
        raise ValueError("Configuration exceeds 50 KB")
    now, model_id = _now(), str(uuid.uuid4())
    with _connect() as con:
        con.execute(
            """INSERT INTO foundry_models
               (id,project_id,name,description,task_type,framework,base_model,lifecycle_status,configuration,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (model_id, project_id, name, description, task_type, framework, base_model, "draft", encoded, now, now),
        )
    return get_model(model_id)


def list_models(project_id=None):
    with _connect() as con:
        if project_id:
            rows = con.execute("SELECT * FROM foundry_models WHERE project_id=? ORDER BY updated_at DESC LIMIT 500", (project_id,)).fetchall()
        else:
            rows = con.execute("SELECT * FROM foundry_models ORDER BY updated_at DESC LIMIT 500").fetchall()
    return [_decode(row) for row in rows]


def get_model(model_id):
    with _connect() as con:
        row = con.execute("SELECT * FROM foundry_models WHERE id=?", (model_id,)).fetchone()
    return _decode(row)


def update_model(model_id, *, lifecycle_status=None, configuration=None, description=None):
    model = get_model(model_id)
    if not model:
        return None
    updates = {}
    if lifecycle_status is not None:
        if lifecycle_status not in MODEL_STATUSES:
            raise ValueError("Unsupported model lifecycle status")
        updates["lifecycle_status"] = lifecycle_status
    if configuration is not None:
        if not isinstance(configuration, dict):
            raise ValueError("Configuration must be an object")
        encoded = json.dumps(configuration, separators=(",", ":"), sort_keys=True)
        if len(encoded) > 50000:
            raise ValueError("Configuration exceeds 50 KB")
        updates["configuration"] = encoded
    if description is not None:
        if len(description) > 2000:
            raise ValueError("Description exceeds 2000 characters")
        updates["description"] = description.strip()
    if not updates:
        return model
    updates["updated_at"] = _now()
    sql = ", ".join(f"{key}=?" for key in updates)
    with _connect() as con:
        con.execute(f"UPDATE foundry_models SET {sql} WHERE id=?", (*updates.values(), model_id))
    return get_model(model_id)


def create_model_version(model_id, notes="", *, artifact_id=None, artifact_uri=None, source_run_id=None, metrics=None):
    if not isinstance(notes, str) or len(notes) > 2000:
        raise ValueError("Version notes must be at most 2000 characters")
    model = get_model(model_id)
    if not model:
        return None
    artifact_values = (artifact_id, artifact_uri, source_run_id)
    if any(value is not None for value in artifact_values) and not all(
        isinstance(value, str) and value.strip() for value in artifact_values
    ):
        raise ValueError("Artifact ID, URI and source run ID must be provided together")
    if metrics is not None:
        if not isinstance(metrics, dict):
            raise ValueError("Version metrics must be an object")
        try:
            metrics_json = json.dumps(metrics, separators=(",", ":"), sort_keys=True, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("Version metrics must contain finite JSON values") from exc
        if len(metrics_json.encode("utf-8")) > 50_000:
            raise ValueError("Version metrics exceed 50 KB")
    else:
        metrics_json = None
    with _connect() as con:
        if source_run_id:
            existing = con.execute(
                "SELECT * FROM foundry_model_versions WHERE source_run_id=?",
                (source_run_id,),
            ).fetchone()
            if existing is not None:
                if existing["model_id"] != model_id or existing["artifact_id"] != artifact_id:
                    raise ValueError("Source run was already promoted to a different model version")
                return _decode(existing)
        row = con.execute("SELECT COALESCE(MAX(version),0) AS latest FROM foundry_model_versions WHERE model_id=?", (model_id,)).fetchone()
        version = int(row["latest"]) + 1
        version_id = str(uuid.uuid4())
        con.execute(
            """INSERT INTO foundry_model_versions(
                id,model_id,version,configuration,notes,created_at,
                artifact_id,artifact_uri,source_run_id,metrics_json
            ) VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (
                version_id, model_id, version,
                json.dumps(model["configuration"], separators=(",", ":"), sort_keys=True),
                notes.strip(), _now(), artifact_id, artifact_uri, source_run_id, metrics_json,
            ),
        )
        created = con.execute("SELECT * FROM foundry_model_versions WHERE id=?", (version_id,)).fetchone()
    return _decode(created)


def list_model_versions(model_id):
    if not get_model(model_id):
        return None
    with _connect() as con:
        rows = con.execute("SELECT * FROM foundry_model_versions WHERE model_id=? ORDER BY version DESC", (model_id,)).fetchall()
    return [_decode(row) for row in rows]
