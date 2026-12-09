"""Durable experiment-run queue and lifecycle for PolyGen AI Model Foundry.

This module is the control plane only. It persists run requests and exposes
atomic worker-claim/result operations; it deliberately does not pretend to
execute training. A registered compute adapter/worker must call these methods.
"""
import hmac
import json
import math
import secrets
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import DATABASE_PATH
from app.services import foundry as foundry_service
from app.services import foundry_datasets as dataset_service

MAX_JSON_BYTES = 50_000
MAX_ERROR_LENGTH = 2_000
MAX_WORKER_ID_LENGTH = 120
MIN_LEASE_SECONDS = 30
MAX_LEASE_SECONDS = 600
DEFAULT_LEASE_SECONDS = 120
MAX_RUN_ATTEMPTS = 3
RUN_STATUSES = {"queued", "running", "succeeded", "failed", "cancelled"}


def _now():
    return datetime.now(timezone.utc).isoformat()


def _connect():
    path = Path(DATABASE_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=30, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("""
        CREATE TABLE IF NOT EXISTS foundry_experiment_runs (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            model_id TEXT NOT NULL,
            dataset_id TEXT NOT NULL,
            status TEXT NOT NULL,
            parameters_json TEXT NOT NULL,
            metrics_json TEXT,
            artifact_uri TEXT,
            error TEXT,
            worker_id TEXT,
            attempt INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            started_at TEXT,
            finished_at TEXT,
            lease_token TEXT,
            lease_expires_at TEXT,
            heartbeat_at TEXT,
            cancel_requested INTEGER NOT NULL DEFAULT 0,
            idempotency_key TEXT
        )
    """)
    existing_columns = {row["name"] for row in con.execute("PRAGMA table_info(foundry_experiment_runs)").fetchall()}
    migrations = {
        "lease_token": "TEXT",
        "lease_expires_at": "TEXT",
        "heartbeat_at": "TEXT",
        "cancel_requested": "INTEGER NOT NULL DEFAULT 0",
        "idempotency_key": "TEXT",
    }
    for column, definition in migrations.items():
        if column not in existing_columns:
            con.execute(f"ALTER TABLE foundry_experiment_runs ADD COLUMN {column} {definition}")
    con.execute("""
        CREATE INDEX IF NOT EXISTS idx_foundry_runs_status_created
        ON foundry_experiment_runs(status, created_at)
    """)
    con.execute("""
        CREATE INDEX IF NOT EXISTS idx_foundry_runs_lease_expiry
        ON foundry_experiment_runs(status, lease_expires_at)
    """)
    con.execute("""
        CREATE INDEX IF NOT EXISTS idx_foundry_runs_project_created
        ON foundry_experiment_runs(project_id, created_at)
    """)
    con.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_foundry_run_idempotency
        ON foundry_experiment_runs(idempotency_key)
        WHERE idempotency_key IS NOT NULL
    """)
    return con


def _decode(row):
    if row is None:
        return None
    item = dict(row)
    item["parameters"] = json.loads(item.pop("parameters_json"))
    metrics = item.pop("metrics_json")
    item["metrics"] = json.loads(metrics) if metrics else None
    # Lease tokens are returned only once by claim_next_run, never by ordinary
    # user-facing run reads.
    item.pop("lease_token", None)
    item.pop("idempotency_key", None)
    item["cancel_requested"] = bool(item.get("cancel_requested", 0))
    return item


def _encode_object(value, label):
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be an object")
    if any(not isinstance(key, str) for key in value):
        raise ValueError(f"{label} keys must be strings")
    try:
        encoded = json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must contain valid JSON values") from exc
    if len(encoded.encode("utf-8")) > MAX_JSON_BYTES:
        raise ValueError(f"{label} exceeds 50 KB")
    return encoded


def create_run(*, model_id, dataset_id, parameters=None, idempotency_key=None):
    model = foundry_service.get_model(model_id)
    if model is None:
        raise LookupError("Foundry model not found")
    dataset = dataset_service.get_dataset(dataset_id)
    if dataset is None:
        raise LookupError("Foundry dataset not found")
    if not model.get("project_id") or model["project_id"] != dataset["project_id"]:
        raise ValueError("Selected dataset and model must belong to the same project")
    if dataset.get("status") != "ready":
        raise ValueError("Dataset must pass validation before it can be used for an experiment")
    if model.get("lifecycle_status") == "archived":
        raise ValueError("Archived models cannot start experiments")
    if idempotency_key is not None:
        if not isinstance(idempotency_key, str) or not idempotency_key.strip() or len(idempotency_key) > 160:
            raise ValueError("Idempotency key must contain 1 to 160 characters")

    encoded_parameters = _encode_object(parameters if parameters is not None else {}, "Run parameters")
    now, run_id = _now(), str(uuid.uuid4())
    con = _connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        if idempotency_key:
            existing = con.execute(
                "SELECT * FROM foundry_experiment_runs WHERE idempotency_key=?",
                (idempotency_key,),
            ).fetchone()
            if existing is not None:
                if existing["model_id"] != model_id or existing["dataset_id"] != dataset_id:
                    raise ValueError("Idempotency key was already used for a different experiment")
                con.commit()
                return _decode(existing)
        con.execute(
            """INSERT INTO foundry_experiment_runs
               (id, project_id, model_id, dataset_id, status, parameters_json,
                created_at, updated_at, idempotency_key)
               VALUES (?, ?, ?, ?, 'queued', ?, ?, ?, ?)""",
            (run_id, model["project_id"], model_id, dataset_id, encoded_parameters, now, now, idempotency_key),
        )
        con.commit()
    except sqlite3.IntegrityError:
        con.rollback()
        if idempotency_key:
            existing = con.execute(
                "SELECT * FROM foundry_experiment_runs WHERE idempotency_key=?",
                (idempotency_key,),
            ).fetchone()
            if existing is not None and existing["model_id"] == model_id and existing["dataset_id"] == dataset_id:
                return _decode(existing)
        raise ValueError("Experiment run idempotency key conflicts with an existing run")
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return get_run(run_id)


def get_run(run_id):
    with _connect() as con:
        row = con.execute(
            "SELECT * FROM foundry_experiment_runs WHERE id=?", (run_id,)
        ).fetchone()
    return _decode(row)


def list_runs(*, project_id=None, model_id=None, status=None, limit=100):
    if status is not None and status not in RUN_STATUSES:
        raise ValueError("Unsupported experiment run status")
    if not 1 <= limit <= 200:
        raise ValueError("Run list limit must be between 1 and 200")
    clauses, values = [], []
    for column, value in (("project_id", project_id), ("model_id", model_id), ("status", status)):
        if value is not None:
            clauses.append(f"{column}=?")
            values.append(value)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with _connect() as con:
        rows = con.execute(
            f"SELECT * FROM foundry_experiment_runs {where} ORDER BY created_at DESC LIMIT ?",
            (*values, limit),
        ).fetchall()
    return [_decode(row) for row in rows]


def _validate_lease_seconds(lease_seconds):
    if isinstance(lease_seconds, bool) or not isinstance(lease_seconds, int):
        raise ValueError("Lease duration must be an integer")
    if not MIN_LEASE_SECONDS <= lease_seconds <= MAX_LEASE_SECONDS:
        raise ValueError(f"Lease duration must be between {MIN_LEASE_SECONDS} and {MAX_LEASE_SECONDS} seconds")


def claim_next_run(worker_id, lease_seconds=DEFAULT_LEASE_SECONDS, frameworks=None, task_types=None, capabilities=None):
    worker_id = (worker_id or "").strip()
    if not worker_id or len(worker_id) > MAX_WORKER_ID_LENGTH:
        raise ValueError("Worker ID is required and must be at most 120 characters")
    _validate_lease_seconds(lease_seconds)
    now_dt = datetime.now(timezone.utc)
    now = now_dt.isoformat()
    expires = (now_dt.timestamp() + lease_seconds)
    lease_expires_at = datetime.fromtimestamp(expires, timezone.utc).isoformat()
    lease_token = secrets.token_urlsafe(32)
    con = _connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        clauses = ["r.status='queued'"]
        values = []
        if capabilities is not None:
            if not isinstance(capabilities, (list, tuple)) or not 1 <= len(capabilities) <= 20:
                raise ValueError("Worker capabilities must contain 1 to 20 framework/task pairs")
            pairs = []
            for item in capabilities:
                if not isinstance(item, dict):
                    raise ValueError("Each worker capability must contain framework and task_type")
                framework = item.get("framework")
                task_type = item.get("task_type")
                if not isinstance(framework, str) or not framework.strip() or len(framework) > 80:
                    raise ValueError("Worker capability framework must contain 1 to 80 characters")
                if not isinstance(task_type, str) or not task_type.strip() or len(task_type) > 80:
                    raise ValueError("Worker capability task_type must contain 1 to 80 characters")
                pairs.append("(m.framework=? AND m.task_type=?)")
                values.extend((framework.strip(), task_type.strip()))
            clauses.append("(" + " OR ".join(pairs) + ")")
        else:
            for column, supported in (("m.framework", frameworks), ("m.task_type", task_types)):
                if supported is not None:
                    if not isinstance(supported, (list, tuple)) or len(supported) > 20:
                        raise ValueError("Worker capabilities must be lists of at most 20 values")
                    normalized = [str(item).strip() for item in supported]
                    if any(not item or len(item) > 80 for item in normalized):
                        raise ValueError("Worker capability values must contain 1 to 80 characters")
                    if not normalized:
                        return None
                    clauses.append(column + " IN (" + ",".join("?" for _ in normalized) + ")")
                    values.extend(normalized)
        query = (
            "SELECT r.id FROM foundry_experiment_runs r "
            "JOIN foundry_models m ON m.id=r.model_id "
            "WHERE " + " AND ".join(clauses) +
            " ORDER BY r.created_at, r.id LIMIT 1"
        )
        row = con.execute(query, values).fetchone()
        if row is None:
            con.commit()
            return None
        changed = con.execute(
            """UPDATE foundry_experiment_runs
               SET status='running', worker_id=?, attempt=attempt+1,
                   started_at=?, updated_at=?, error=NULL, lease_token=?,
                   lease_expires_at=?, heartbeat_at=?, cancel_requested=0
               WHERE id=? AND status='queued'""",
            (worker_id, now, now, lease_token, lease_expires_at, now, row["id"]),
        ).rowcount
        con.commit()
        if changed != 1:
            return None
        run = get_run(row["id"])
        run["lease_token"] = lease_token
        return run
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def heartbeat_run(run_id, worker_id, lease_token, lease_seconds=DEFAULT_LEASE_SECONDS):
    _validate_lease_seconds(lease_seconds)
    now_dt = datetime.now(timezone.utc)
    now = now_dt.isoformat()
    expires = datetime.fromtimestamp(now_dt.timestamp() + lease_seconds, timezone.utc).isoformat()
    con = _connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        row = _assert_worker_run(con, run_id, worker_id, lease_token=lease_token)
        if row["lease_expires_at"] and row["lease_expires_at"] <= now:
            raise PermissionError("Worker lease has expired; reclaim the run before continuing")
        changed = con.execute(
            """UPDATE foundry_experiment_runs
               SET heartbeat_at=?, lease_expires_at=?, updated_at=?
               WHERE id=? AND status='running' AND worker_id=? AND lease_token=?""",
            (now, expires, now, run_id, worker_id, lease_token),
        ).rowcount
        if changed != 1:
            raise PermissionError("Worker lease is no longer valid")
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return get_run(run_id)


def is_cancel_requested(run_id, worker_id, lease_token):
    con = _connect()
    try:
        row = _assert_worker_run(con, run_id, worker_id, lease_token=lease_token)
        return bool(row["cancel_requested"])
    finally:
        con.close()


def get_leased_run(run_id, worker_id, lease_token):
    """Return a run only to the worker holding its current lease."""
    con = _connect()
    try:
        _assert_worker_run(con, run_id, worker_id, lease_token=lease_token)
    finally:
        con.close()
    return get_run(run_id)


def acknowledge_cancel(run_id, worker_id, lease_token):
    now = _now()
    con = _connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        row = _assert_worker_run(con, run_id, worker_id, lease_token=lease_token)
        if not row["cancel_requested"]:
            raise ValueError("Cancellation has not been requested")
        con.execute(
            """UPDATE foundry_experiment_runs
               SET status='cancelled', finished_at=?, updated_at=?,
                   lease_token=NULL, lease_expires_at=NULL, heartbeat_at=NULL
               WHERE id=? AND status='running' AND worker_id=? AND lease_token=?""",
            (now, now, run_id, worker_id, lease_token),
        )
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return get_run(run_id)


def recover_expired_runs(max_attempts=MAX_RUN_ATTEMPTS):
    if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or not 1 <= max_attempts <= 10:
        raise ValueError("Maximum attempts must be between 1 and 10")
    now = _now()
    con = _connect()
    requeued = failed = 0
    try:
        con.execute("BEGIN IMMEDIATE")
        rows = con.execute(
            """SELECT id, attempt, cancel_requested FROM foundry_experiment_runs
               WHERE status='running' AND lease_expires_at IS NOT NULL AND lease_expires_at<=?
               ORDER BY lease_expires_at, id""",
            (now,),
        ).fetchall()
        for row in rows:
            if row["cancel_requested"]:
                con.execute(
                    """UPDATE foundry_experiment_runs
                       SET status='cancelled', error='Worker lease expired after cancellation request',
                           finished_at=?, updated_at=?, worker_id=NULL, lease_token=NULL,
                           lease_expires_at=NULL, heartbeat_at=NULL
                       WHERE id=? AND status='running'""",
                    (now, now, row["id"]),
                )
            elif row["attempt"] >= max_attempts:
                con.execute(
                    """UPDATE foundry_experiment_runs
                       SET status='failed', error='Worker lease expired after maximum attempts',
                           finished_at=?, updated_at=?, worker_id=NULL, lease_token=NULL,
                           lease_expires_at=NULL, heartbeat_at=NULL
                       WHERE id=? AND status='running'""",
                    (now, now, row["id"]),
                )
                failed += 1
            else:
                con.execute(
                    """UPDATE foundry_experiment_runs
                       SET status='queued', error='Worker lease expired; run requeued',
                           updated_at=?, worker_id=NULL, started_at=NULL, lease_token=NULL,
                           lease_expires_at=NULL, heartbeat_at=NULL, cancel_requested=0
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




def _assert_worker_run(con, run_id, worker_id, lease_token=None):
    row = con.execute(
        "SELECT * FROM foundry_experiment_runs WHERE id=?", (run_id,)
    ).fetchone()
    if row is None:
        raise LookupError("Experiment run not found")
    if row["worker_id"] != worker_id:
        raise PermissionError("Experiment run is owned by a different worker")
    # Check the lease before lifecycle status so a revoked/stale token cannot be
    # mistaken for a mere state conflict after a worker lease expires.
    if row["lease_token"] and (
        not isinstance(lease_token, str)
        or not hmac.compare_digest(row["lease_token"], lease_token)
    ):
        raise PermissionError("Worker lease token is required or invalid")
    if lease_token is not None and not row["lease_token"]:
        raise PermissionError("Worker lease token is required or invalid")
    if row["status"] != "running":
        raise ValueError("Only running experiments can be completed or failed")
    return row


def complete_run(run_id, worker_id, metrics, artifact_uri=None, lease_token=None):
    if not isinstance(metrics, dict):
        raise ValueError("Run metrics must be an object")
    for name, value in metrics.items():
        if not isinstance(name, str) or isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("Run metrics must contain numeric values only")
        if not math.isfinite(value):
            raise ValueError("Run metrics must be finite numbers")
    encoded_metrics = _encode_object(metrics, "Run metrics")
    if artifact_uri is not None and (not isinstance(artifact_uri, str) or len(artifact_uri) > 1000):
        raise ValueError("Artifact URI must be a string of at most 1000 characters")
    now = _now()
    con = _connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        row = _assert_worker_run(con, run_id, worker_id, lease_token=lease_token)
        if row["cancel_requested"]:
            raise ValueError("Cancellation was requested; acknowledge cancellation instead of completing")
        changed = con.execute(
            """UPDATE foundry_experiment_runs
               SET status='succeeded', metrics_json=?, artifact_uri=?, error=NULL,
                   finished_at=?, updated_at=?, lease_token=NULL,
                   lease_expires_at=NULL, heartbeat_at=NULL
               WHERE id=? AND status='running' AND worker_id=?""",
            (encoded_metrics, artifact_uri, now, now, run_id, worker_id),
        ).rowcount
        if changed != 1:
            raise ValueError("Experiment run changed before completion")
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return get_run(run_id)


def fail_run(run_id, worker_id, error, lease_token=None):
    message = str(error).strip()
    if not message:
        message = "Worker reported an unspecified error."
    message = message[:MAX_ERROR_LENGTH]
    now = _now()
    con = _connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        _assert_worker_run(con, run_id, worker_id, lease_token=lease_token)
        changed = con.execute(
            """UPDATE foundry_experiment_runs
               SET status='failed', error=?, finished_at=?, updated_at=?,
                   lease_token=NULL, lease_expires_at=NULL, heartbeat_at=NULL
               WHERE id=? AND status='running' AND worker_id=?""",
            (message, now, now, run_id, worker_id),
        ).rowcount
        if changed != 1:
            raise ValueError("Experiment run changed before failure could be recorded")
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return get_run(run_id)


def cancel_run(run_id):
    now = _now()
    con = _connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute(
            "SELECT status FROM foundry_experiment_runs WHERE id=?", (run_id,)
        ).fetchone()
        if row is None:
            con.commit()
            return None
        if row["status"] == "running":
            changed = con.execute(
                """UPDATE foundry_experiment_runs
                   SET cancel_requested=1, updated_at=?
                   WHERE id=? AND status='running' AND cancel_requested=0""",
                (now, run_id),
            ).rowcount
            if changed != 1:
                raise ValueError("Cancellation has already been requested")
        elif row["status"] == "queued":
            changed = con.execute(
                """UPDATE foundry_experiment_runs
                   SET status='cancelled', updated_at=?, finished_at=?
                   WHERE id=? AND status='queued'""",
                (now, now, run_id),
            ).rowcount
            if changed != 1:
                raise ValueError("Experiment run changed before cancellation")
        else:
            raise ValueError("Only queued or running experiments can be cancelled")
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return get_run(run_id)
