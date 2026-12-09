"""Append-only experiment telemetry for the PolyGen AI Model Foundry.

The service stores worker-produced log events, metric snapshots and checkpoint
references. Checkpoint rows are metadata only; the worker must upload the actual
artifact to durable storage before registering its URI.
"""
import json
import math
from datetime import datetime, timezone

from app.services import foundry_runs

EVENT_LEVELS = {"info", "warning", "error"}
ARTIFACT_SCHEMES = ("https://", "s3://", "r2://", "hf://")
MAX_MESSAGE_LENGTH = 2_000
MAX_URI_LENGTH = 1_000
MAX_TRACKING_ITEMS = 500


def _now():
    return datetime.now(timezone.utc).isoformat()


def _connect():
    con = foundry_runs._connect()
    con.execute("""
        CREATE TABLE IF NOT EXISTS foundry_run_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT NOT NULL,
            worker_id TEXT NOT NULL,
            level TEXT NOT NULL,
            message TEXT NOT NULL,
            metadata_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    con.execute("""
        CREATE INDEX IF NOT EXISTS idx_foundry_run_events
        ON foundry_run_events(run_id, id)
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS foundry_run_metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT NOT NULL,
            worker_id TEXT NOT NULL,
            step INTEGER NOT NULL CHECK(step >= 0),
            metrics_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(run_id, step)
        )
    """)
    con.execute("""
        CREATE INDEX IF NOT EXISTS idx_foundry_run_metrics
        ON foundry_run_metrics(run_id, step)
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS foundry_run_checkpoints (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT NOT NULL,
            worker_id TEXT NOT NULL,
            name TEXT NOT NULL,
            step INTEGER NOT NULL CHECK(step >= 0),
            artifact_uri TEXT NOT NULL,
            metrics_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(run_id, name, step)
        )
    """)
    con.execute("""
        CREATE INDEX IF NOT EXISTS idx_foundry_run_checkpoints
        ON foundry_run_checkpoints(run_id, step)
    """)
    return con


def _assert_step(step):
    if isinstance(step, bool) or not isinstance(step, int) or not 0 <= step <= 1_000_000_000:
        raise ValueError("Step must be an integer between 0 and 1000000000")


def _validate_metrics(metrics):
    if not isinstance(metrics, dict) or not metrics:
        raise ValueError("Metrics must be a non-empty object")
    for name, value in metrics.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Metric names must be non-empty strings")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("Metrics must contain numeric values only")
        if not math.isfinite(value):
            raise ValueError("Metrics must be finite numbers")
    return foundry_runs._encode_object(metrics, "Tracking metrics")


def _decode_json(value):
    return json.loads(value) if value else {}


def record_event(run_id, worker_id, level, message, metadata=None, lease_token=None):
    if level not in EVENT_LEVELS:
        raise ValueError("Event level must be info, warning or error")
    if not isinstance(message, str) or not message.strip() or len(message) > MAX_MESSAGE_LENGTH:
        raise ValueError("Event message must contain 1 to 2000 characters")
    encoded = foundry_runs._encode_object(metadata if metadata is not None else {}, "Event metadata")
    con = _connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        foundry_runs._assert_worker_run(con, run_id, worker_id, lease_token=lease_token)
        cursor = con.execute(
            """INSERT INTO foundry_run_events
               (run_id, worker_id, level, message, metadata_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (run_id, worker_id, level, message.strip(), encoded, _now()),
        )
        event_id = cursor.lastrowid
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return next(item for item in get_tracking(run_id)["events"] if item["id"] == event_id)


def record_metrics(run_id, worker_id, step, metrics, lease_token=None):
    _assert_step(step)
    encoded = _validate_metrics(metrics)
    con = _connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        foundry_runs._assert_worker_run(con, run_id, worker_id, lease_token=lease_token)
        cursor = con.execute(
            """INSERT INTO foundry_run_metrics
               (run_id, worker_id, step, metrics_json, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (run_id, worker_id, step, encoded, _now()),
        )
        metric_id = cursor.lastrowid
        con.commit()
    except Exception as exc:
        con.rollback()
        if isinstance(exc, foundry_runs.sqlite3.IntegrityError):
            raise ValueError("Metrics for this step have already been recorded") from exc
        raise
    finally:
        con.close()
    return next(item for item in get_tracking(run_id)["metrics"] if item["id"] == metric_id)


def record_checkpoint(run_id, worker_id, name, step, artifact_uri, metrics=None, lease_token=None):
    _assert_step(step)
    if not isinstance(name, str) or not name.strip() or len(name) > 120:
        raise ValueError("Checkpoint name must contain 1 to 120 characters")
    if (not isinstance(artifact_uri, str) or len(artifact_uri) > MAX_URI_LENGTH
            or not artifact_uri.startswith(ARTIFACT_SCHEMES)):
        raise ValueError("Checkpoint URI must use https, s3, r2 or hf storage")
    encoded = foundry_runs._encode_object(metrics if metrics is not None else {}, "Checkpoint metrics")
    for value in (metrics or {}).values():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError("Checkpoint metrics must contain finite numeric values only")
    con = _connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        foundry_runs._assert_worker_run(con, run_id, worker_id, lease_token=lease_token)
        cursor = con.execute(
            """INSERT INTO foundry_run_checkpoints
               (run_id, worker_id, name, step, artifact_uri, metrics_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (run_id, worker_id, name.strip(), step, artifact_uri, encoded, _now()),
        )
        checkpoint_id = cursor.lastrowid
        con.commit()
    except Exception as exc:
        con.rollback()
        if isinstance(exc, foundry_runs.sqlite3.IntegrityError):
            raise ValueError("A checkpoint with this name and step already exists") from exc
        raise
    finally:
        con.close()
    return next(item for item in get_tracking(run_id)["checkpoints"] if item["id"] == checkpoint_id)


def get_tracking(run_id, limit=100):
    if not 1 <= limit <= MAX_TRACKING_ITEMS:
        raise ValueError("Tracking limit must be between 1 and 500")
    if foundry_runs.get_run(run_id) is None:
        return None
    con = _connect()
    try:
        events = con.execute(
            "SELECT * FROM foundry_run_events WHERE run_id=? ORDER BY id DESC LIMIT ?",
            (run_id, limit),
        ).fetchall()
        metrics = con.execute(
            "SELECT * FROM foundry_run_metrics WHERE run_id=? ORDER BY step DESC LIMIT ?",
            (run_id, limit),
        ).fetchall()
        checkpoints = con.execute(
            "SELECT * FROM foundry_run_checkpoints WHERE run_id=? ORDER BY step DESC, id DESC LIMIT ?",
            (run_id, limit),
        ).fetchall()
    finally:
        con.close()
    return {
        "run_id": run_id,
        "events": [
            {**dict(row), "metadata": _decode_json(row["metadata_json"])}
            for row in reversed(events)
        ],
        "metrics": [
            {**dict(row), "metrics": _decode_json(row["metrics_json"])}
            for row in reversed(metrics)
        ],
        "checkpoints": [
            {**dict(row), "metrics": _decode_json(row["metrics_json"])}
            for row in reversed(checkpoints)
        ],
    }
