"""Project-scoped model deployments and asynchronous inference request queue."""
import hmac
import json
import math
import secrets
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from app.core.config import DATABASE_PATH
from app.core.sqlite import connect_database

MAX_INPUT_BYTES = 50_000
MAX_RESULT_BYTES = 200_000
MAX_REQUEST_ATTEMPTS = 3
MIN_LEASE_SECONDS = 30
MAX_LEASE_SECONDS = 900
DEFAULT_LEASE_SECONDS = 300


def _now():
    return datetime.now(timezone.utc).isoformat()


def _connect():
    con = connect_database(DATABASE_PATH)
    con.execute("""
        CREATE TABLE IF NOT EXISTS foundry_deployments (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            model_id TEXT NOT NULL,
            version_id TEXT NOT NULL,
            version INTEGER NOT NULL,
            artifact_id TEXT NOT NULL,
            artifact_uri TEXT NOT NULL,
            framework TEXT NOT NULL,
            task_type TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('active','replaced','disabled','failed')),
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(model_id, version_id)
        )
    """)
    deployment_columns = {row["name"] for row in con.execute("PRAGMA table_info(foundry_deployments)").fetchall()}
    if "notes" not in deployment_columns:
        con.execute("ALTER TABLE foundry_deployments ADD COLUMN notes TEXT NOT NULL DEFAULT ''")
    con.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_foundry_deployments_one_active
        ON foundry_deployments(model_id) WHERE status='active'
    """)
    con.execute("""
        CREATE INDEX IF NOT EXISTS idx_foundry_deployments_project
        ON foundry_deployments(project_id, status, created_at)
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS foundry_inference_requests (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            deployment_id TEXT NOT NULL,
            model_id TEXT NOT NULL,
            version_id TEXT NOT NULL,
            framework TEXT NOT NULL,
            task_type TEXT NOT NULL,
            input_json TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('queued','running','succeeded','failed')),
            result_json TEXT,
            error TEXT,
            worker_id TEXT,
            lease_token TEXT,
            lease_expires_at TEXT,
            attempt INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            started_at TEXT,
            finished_at TEXT,
            idempotency_key TEXT
        )
    """)
    con.execute("""
        CREATE INDEX IF NOT EXISTS idx_foundry_inference_queue
        ON foundry_inference_requests(status, created_at)
    """)
    con.execute("""
        CREATE INDEX IF NOT EXISTS idx_foundry_inference_project
        ON foundry_inference_requests(project_id, created_at)
    """)
    con.execute("""
        CREATE INDEX IF NOT EXISTS idx_foundry_inference_lease
        ON foundry_inference_requests(status, lease_expires_at)
    """)
    con.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_foundry_inference_idempotency
        ON foundry_inference_requests(idempotency_key)
        WHERE idempotency_key IS NOT NULL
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


def _json(value, label, maximum):
    try:
        encoded = json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must contain finite JSON values") from exc
    if len(encoded.encode("utf-8")) > maximum:
        raise ValueError(f"{label} exceeds {maximum} bytes")
    return encoded


def _decode(row):
    if row is None:
        return None
    item = dict(row)
    item.pop("lease_token", None)
    try:
        item["inputs"] = json.loads(item.pop("input_json"))
    except (TypeError, json.JSONDecodeError):
        item["inputs"] = {}
    raw = item.pop("result_json")
    try:
        item["result"] = json.loads(raw) if raw else None
    except (TypeError, json.JSONDecodeError):
        item["result"] = None
    return item


def _lease_seconds(value):
    if isinstance(value, bool) or not isinstance(value, int) or not MIN_LEASE_SECONDS <= value <= MAX_LEASE_SECONDS:
        raise ValueError(f"Lease duration must be between {MIN_LEASE_SECONDS} and {MAX_LEASE_SECONDS} seconds")


def create_deployment(project_id, model, version, artifact, notes=''):
    if not project_id or model.get("project_id") != project_id:
        raise ValueError("Model does not belong to the selected project")
    if not version or version.get("model_id") != model.get("id"):
        raise ValueError("Model version does not belong to the selected model")
    if not version.get("artifact_id") or not version.get("artifact_uri"):
        raise ValueError("Only model versions with verified artifacts can be deployed")
    if artifact.get("id") != version["artifact_id"] or artifact.get("uri") != version["artifact_uri"]:
        raise ValueError("Verified artifact does not match the selected model version")
    if artifact.get("status") != "verified":
        raise ValueError("Artifact must be verified before deployment")
    if not isinstance(notes, str) or len(notes) > 1000:
        raise ValueError("Deployment notes must be at most 1000 characters")

    now = _now()
    deployment_id = str(uuid.uuid4())
    con = _connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        existing = con.execute(
            "SELECT * FROM foundry_deployments WHERE model_id=? AND version_id=?",
            (model["id"], version["id"]),
        ).fetchone()
        if existing and existing["status"] == "active":
            con.commit()
            return dict(existing)
        con.execute(
            """UPDATE foundry_deployments SET status='replaced', updated_at=?
               WHERE model_id=? AND status='active'""",
            (now, model["id"]),
        )
        if existing is not None:
            con.execute(
                """UPDATE foundry_deployments SET project_id=?,version=?,artifact_id=?,
                   artifact_uri=?,framework=?,task_type=?,status='active',notes=?,updated_at=?
                   WHERE id=?""",
                (
                    project_id, version["version"], artifact["id"], artifact["uri"],
                    model["framework"], model["task_type"], notes.strip(), now, existing["id"],
                ),
            )
            deployment_id = existing["id"]
        else:
            con.execute(
                """INSERT INTO foundry_deployments(
                    id,project_id,model_id,version_id,version,artifact_id,artifact_uri,
                    framework,task_type,status,notes,created_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,'active',?,?,?)""",
                (
                    deployment_id, project_id, model["id"], version["id"], version["version"],
                    artifact["id"], artifact["uri"], model["framework"], model["task_type"],
                    notes.strip(), now, now,
                ),
            )
        row = con.execute("SELECT * FROM foundry_deployments WHERE id=?", (deployment_id,)).fetchone()
        con.commit()
        return dict(row)
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def get_deployment(deployment_id):
    with _connection() as con:
        row = con.execute("SELECT * FROM foundry_deployments WHERE id=?", (deployment_id,)).fetchone()
    return dict(row) if row else None


def get_project_deployment(project_id, deployment_id):
    with _connection() as con:
        row = con.execute(
            "SELECT * FROM foundry_deployments WHERE id=? AND project_id=?",
            (deployment_id, project_id),
        ).fetchone()
    return dict(row) if row else None


def list_deployments(project_id, limit=100):
    if not 1 <= limit <= 200:
        raise ValueError("Deployment list limit must be between 1 and 200")
    with _connection() as con:
        rows = con.execute(
            "SELECT * FROM foundry_deployments WHERE project_id=? ORDER BY updated_at DESC LIMIT ?",
            (project_id, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def disable_deployment(deployment_id):
    now = _now()
    with _connection() as con:
        changed = con.execute(
            "UPDATE foundry_deployments SET status='disabled', updated_at=? WHERE id=? AND status='active'",
            (now, deployment_id),
        ).rowcount
        row = con.execute("SELECT * FROM foundry_deployments WHERE id=?", (deployment_id,)).fetchone()
    if row is None:
        return None
    return dict(row)


def enqueue_inference(deployment_id, project_id, inputs, idempotency_key=None):
    if not isinstance(inputs, dict):
        raise ValueError("Inference inputs must be an object")
    encoded = _json(inputs, "Inference inputs", MAX_INPUT_BYTES)
    if idempotency_key is not None:
        if not isinstance(idempotency_key, str) or not idempotency_key.strip() or len(idempotency_key) > 160:
            raise ValueError("Idempotency key must contain 1 to 160 characters")
    now, request_id = _now(), str(uuid.uuid4())
    with _connection() as con:
        deployment = con.execute(
            "SELECT * FROM foundry_deployments WHERE id=? AND project_id=? AND status='active'",
            (deployment_id, project_id),
        ).fetchone()
        if deployment is None:
            raise LookupError("Active model deployment not found")
        if idempotency_key:
            existing = con.execute(
                "SELECT * FROM foundry_inference_requests WHERE idempotency_key=?",
                (idempotency_key,),
            ).fetchone()
            if existing:
                if existing["deployment_id"] != deployment_id or existing["input_json"] != encoded:
                    raise ValueError("Idempotency key was already used for a different inference request")
                return _decode(existing)
        con.execute(
            """INSERT INTO foundry_inference_requests(
                id,project_id,deployment_id,model_id,version_id,framework,task_type,
                input_json,status,created_at,updated_at,idempotency_key
            ) VALUES(?,?,?,?,?,?,?,?,'queued',?,?,?)""",
            (
                request_id, project_id, deployment_id, deployment["model_id"], deployment["version_id"],
                deployment["framework"], deployment["task_type"], encoded, now, now, idempotency_key,
            ),
        )
        row = con.execute("SELECT * FROM foundry_inference_requests WHERE id=?", (request_id,)).fetchone()
    return _decode(row)


def get_inference_request(request_id):
    with _connection() as con:
        row = con.execute("SELECT * FROM foundry_inference_requests WHERE id=?", (request_id,)).fetchone()
    return _decode(row)


def get_project_inference_request(project_id, request_id):
    with _connection() as con:
        row = con.execute(
            "SELECT * FROM foundry_inference_requests WHERE id=? AND project_id=?",
            (request_id, project_id),
        ).fetchone()
    return _decode(row)


def list_inference_requests(project_id, deployment_id=None, limit=100):
    if not 1 <= limit <= 200:
        raise ValueError("Inference history limit must be between 1 and 200")
    clauses = ["project_id=?"]
    values = [project_id]
    if deployment_id:
        clauses.append("deployment_id=?")
        values.append(deployment_id)
    with _connection() as con:
        rows = con.execute(
            "SELECT * FROM foundry_inference_requests WHERE " + " AND ".join(clauses) +
            " ORDER BY created_at DESC LIMIT ?",
            (*values, limit),
        ).fetchall()
    return [_decode(row) for row in rows]


def claim_next_inference(worker_id, capabilities, lease_seconds=DEFAULT_LEASE_SECONDS):
    worker_id = (worker_id or "").strip()
    if not worker_id or len(worker_id) > 120:
        raise ValueError("Worker ID is required and must be at most 120 characters")
    _lease_seconds(lease_seconds)
    if not isinstance(capabilities, (list, tuple)) or not 1 <= len(capabilities) <= 20:
        raise ValueError("Worker must advertise 1 to 20 supported inference capabilities")
    pairs, values = [], []
    for item in capabilities:
        if not isinstance(item, dict):
            raise ValueError("Each capability must contain framework and task_type")
        framework, task_type = item.get("framework"), item.get("task_type")
        if not isinstance(framework, str) or not framework.strip() or len(framework) > 80:
            raise ValueError("Capability framework is invalid")
        if not isinstance(task_type, str) or not task_type.strip() or len(task_type) > 80:
            raise ValueError("Capability task_type is invalid")
        pairs.append("(framework=? AND task_type=?)")
        values.extend((framework.strip(), task_type.strip()))
    now_dt = datetime.now(timezone.utc)
    now = now_dt.isoformat()
    expires = datetime.fromtimestamp(now_dt.timestamp() + lease_seconds, timezone.utc).isoformat()
    token = secrets.token_urlsafe(32)
    con = _connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute(
            """SELECT id FROM foundry_inference_requests
               WHERE status='queued' AND (""" + " OR ".join(pairs) + """)
               ORDER BY created_at,id LIMIT 1""",
            values,
        ).fetchone()
        if row is None:
            con.commit()
            return None
        changed = con.execute(
            """UPDATE foundry_inference_requests
               SET status='running',worker_id=?,lease_token=?,lease_expires_at=?,
                   attempt=attempt+1,started_at=?,updated_at=?,error=NULL
               WHERE id=? AND status='queued'""",
            (worker_id, token, expires, now, now, row["id"]),
        ).rowcount
        con.commit()
        if changed != 1:
            return None
        request = get_inference_request(row["id"])
        request["lease_token"] = token
        return request
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def _assert_inference_lease(con, request_id, worker_id, lease_token):
    row = con.execute("SELECT * FROM foundry_inference_requests WHERE id=?", (request_id,)).fetchone()
    if row is None:
        raise LookupError("Inference request not found")
    if row["worker_id"] != worker_id:
        raise PermissionError("Inference request is owned by a different worker")
    if not row["lease_token"] or not isinstance(lease_token, str) or not hmac.compare_digest(row["lease_token"], lease_token):
        raise PermissionError("Inference lease token is invalid")
    if row["status"] != "running":
        raise ValueError("Inference request is not running")
    if row["lease_expires_at"] and row["lease_expires_at"] <= _now():
        raise PermissionError("Inference lease has expired")
    return row


def get_leased_inference_context(request_id, worker_id, lease_token):
    with _connection() as con:
        row = _assert_inference_lease(con, request_id, worker_id, lease_token)
        return _decode(row)


def heartbeat_inference(request_id, worker_id, lease_token, lease_seconds=DEFAULT_LEASE_SECONDS):
    _lease_seconds(lease_seconds)
    now_dt = datetime.now(timezone.utc)
    now = now_dt.isoformat()
    expires = datetime.fromtimestamp(now_dt.timestamp() + lease_seconds, timezone.utc).isoformat()
    con = _connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        _assert_inference_lease(con, request_id, worker_id, lease_token)
        con.execute(
            """UPDATE foundry_inference_requests SET lease_expires_at=?,updated_at=?
               WHERE id=? AND status='running' AND worker_id=? AND lease_token=?""",
            (expires, now, request_id, worker_id, lease_token),
        )
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return get_inference_request(request_id)


def complete_inference(request_id, worker_id, lease_token, result):
    encoded = _json(result, "Inference result", MAX_RESULT_BYTES)
    now = _now()
    con = _connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        _assert_inference_lease(con, request_id, worker_id, lease_token)
        con.execute(
            """UPDATE foundry_inference_requests
               SET status='succeeded',result_json=?,finished_at=?,updated_at=?,
                   lease_token=NULL,lease_expires_at=NULL
               WHERE id=? AND status='running' AND worker_id=? AND lease_token=?""",
            (encoded, now, now, request_id, worker_id, lease_token),
        )
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return get_inference_request(request_id)


def fail_inference(request_id, worker_id, lease_token, error):
    message = str(error or "Inference failed").strip()[:2000] or "Inference failed"
    now = _now()
    con = _connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        _assert_inference_lease(con, request_id, worker_id, lease_token)
        con.execute(
            """UPDATE foundry_inference_requests
               SET status='failed',error=?,finished_at=?,updated_at=?,
                   lease_token=NULL,lease_expires_at=NULL
               WHERE id=? AND status='running' AND worker_id=? AND lease_token=?""",
            (message, now, now, request_id, worker_id, lease_token),
        )
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return get_inference_request(request_id)


def recover_expired_inference(max_attempts=MAX_REQUEST_ATTEMPTS):
    if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or not 1 <= max_attempts <= 10:
        raise ValueError("Maximum inference attempts must be between 1 and 10")
    now = _now()
    requeued = failed = 0
    con = _connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        rows = con.execute(
            """SELECT id,attempt FROM foundry_inference_requests
               WHERE status='running' AND lease_expires_at IS NOT NULL AND lease_expires_at<=?
               ORDER BY lease_expires_at,id""",
            (now,),
        ).fetchall()
        for row in rows:
            if row["attempt"] >= max_attempts:
                con.execute(
                    """UPDATE foundry_inference_requests SET status='failed',
                       error='Inference worker lease expired after maximum attempts',
                       finished_at=?,updated_at=?,worker_id=NULL,lease_token=NULL,lease_expires_at=NULL
                       WHERE id=? AND status='running'""",
                    (now, now, row["id"]),
                )
                failed += 1
            else:
                con.execute(
                    """UPDATE foundry_inference_requests SET status='queued',
                       error='Inference worker lease expired; request requeued',
                       updated_at=?,worker_id=NULL,lease_token=NULL,lease_expires_at=NULL,started_at=NULL
                       WHERE id=? AND status='running'""",
                    (now, row["id"]),
                )
                requeued += 1
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return {"requeued": requeued, "failed": failed}
