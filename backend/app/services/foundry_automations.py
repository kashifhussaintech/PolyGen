"""Declarative, idempotent automation engine for PolyGen AI Model Foundry.

Only explicit, allowlisted workflow actions can execute. Workflow definitions are
data, never Python, shell commands, templates or arbitrary code.
"""
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.core.config import DATABASE_PATH
from app.core.sqlite import connect_database

MAX_STEPS = 20
MAX_NAME_LENGTH = 120
MAX_DESCRIPTION_LENGTH = 1000
MAX_AUTOMATION_ATTEMPTS = 3
MIN_SCHEDULE_SECONDS = 300
MAX_SCHEDULE_SECONDS = 30 * 24 * 60 * 60
MIN_LEASE_SECONDS = 30
MAX_LEASE_SECONDS = 600
DEFAULT_LEASE_SECONDS = 120
EVENT_TYPES = {"dataset.ready", "experiment.succeeded", "experiment.failed"}
STEP_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,40}$")
ACTIONS = {
    "dataset.assert_ready": {"required": {"dataset_id"}, "optional": {"expected_format"}},
    "experiment.enqueue": {"required": {"model_id", "dataset_id"}, "optional": {"parameters"}},
    "notification.emit": {"required": {"message"}, "optional": {"level"}},
}


def _now():
    return datetime.now(timezone.utc)


def _iso(value=None):
    return (value or _now()).isoformat()


def _connect():
    con = connect_database(DATABASE_PATH)
    con.executescript("""
        CREATE TABLE IF NOT EXISTS foundry_automation_workflows (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            created_by TEXT NOT NULL,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            trigger_type TEXT NOT NULL CHECK(trigger_type IN ('manual','event','schedule')),
            trigger_config_json TEXT NOT NULL,
            steps_json TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            next_run_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_foundry_automation_project
        ON foundry_automation_workflows(project_id, enabled, updated_at);
        CREATE INDEX IF NOT EXISTS idx_foundry_automation_schedule
        ON foundry_automation_workflows(trigger_type, enabled, next_run_at);

        CREATE TABLE IF NOT EXISTS foundry_automation_runs (
            id TEXT PRIMARY KEY,
            workflow_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            trigger_type TEXT NOT NULL,
            trigger_payload_json TEXT NOT NULL,
            idempotency_key TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('queued','running','succeeded','failed')),
            result_json TEXT,
            error TEXT,
            worker_id TEXT,
            attempt INTEGER NOT NULL DEFAULT 0,
            lease_token TEXT,
            lease_expires_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            started_at TEXT,
            finished_at TEXT,
            UNIQUE(workflow_id, idempotency_key)
        );
        CREATE INDEX IF NOT EXISTS idx_foundry_automation_runs_queue
        ON foundry_automation_runs(status, created_at);
        CREATE INDEX IF NOT EXISTS idx_foundry_automation_runs_project
        ON foundry_automation_runs(project_id, created_at);

        CREATE TABLE IF NOT EXISTS foundry_automation_step_results (
            id TEXT PRIMARY KEY,
            automation_run_id TEXT NOT NULL,
            step_id TEXT NOT NULL,
            action TEXT NOT NULL,
            status TEXT NOT NULL,
            output_json TEXT,
            error TEXT,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            UNIQUE(automation_run_id, step_id)
        );

        CREATE TABLE IF NOT EXISTS foundry_automation_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            automation_run_id TEXT NOT NULL,
            level TEXT NOT NULL,
            message TEXT NOT NULL,
            metadata_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_foundry_automation_events_run
        ON foundry_automation_events(automation_run_id, id);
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


def _encode(value, label):
    try:
        encoded = json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must contain valid JSON values") from exc
    if len(encoded.encode("utf-8")) > 50_000:
        raise ValueError(f"{label} exceeds 50 KB")
    return encoded


def _decode_workflow(row):
    if row is None:
        return None
    item = dict(row)
    item["trigger_config"] = json.loads(item.pop("trigger_config_json"))
    item["steps"] = json.loads(item.pop("steps_json"))
    item["enabled"] = bool(item["enabled"])
    return item


def _decode_run(row):
    if row is None:
        return None
    item = dict(row)
    item.pop("lease_token", None)
    item["trigger_payload"] = json.loads(item.pop("trigger_payload_json"))
    result = item.pop("result_json")
    item["result"] = json.loads(result) if result else None
    return item


def validate_definition(name, description, trigger_type, trigger_config, steps):
    name = (name or "").strip()
    description = (description or "").strip()
    if not name or len(name) > MAX_NAME_LENGTH:
        raise ValueError("Workflow name must contain 1 to 120 characters")
    if len(description) > MAX_DESCRIPTION_LENGTH:
        raise ValueError("Workflow description must be at most 1000 characters")
    if trigger_type not in {"manual", "event", "schedule"}:
        raise ValueError("Trigger type must be manual, event or schedule")
    if not isinstance(trigger_config, dict):
        raise ValueError("Trigger configuration must be an object")

    if trigger_type == "manual":
        if trigger_config:
            raise ValueError("Manual workflows do not accept trigger configuration")
    elif trigger_type == "event":
        event_type = trigger_config.get("event_type")
        if event_type not in EVENT_TYPES:
            raise ValueError("Unsupported event trigger type")
        if set(trigger_config) - {"event_type"}:
            raise ValueError("Event trigger configuration contains unsupported fields")
    else:
        if set(trigger_config) != {"every_seconds"}:
            raise ValueError("Schedule trigger requires only every_seconds")
        interval = trigger_config.get("every_seconds")
        if isinstance(interval, bool) or not isinstance(interval, int) or not MIN_SCHEDULE_SECONDS <= interval <= MAX_SCHEDULE_SECONDS:
            raise ValueError(f"Schedule interval must be between {MIN_SCHEDULE_SECONDS} and {MAX_SCHEDULE_SECONDS} seconds")

    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
        raise ValueError(f"Workflow must contain 1 to {MAX_STEPS} steps")
    normalized, seen = [], set()
    for index, raw in enumerate(steps):
        if not isinstance(raw, dict) or set(raw) - {"id", "action", "inputs"}:
            raise ValueError(f"Step {index + 1} must contain only id, action and inputs")
        step_id = raw.get("id")
        action = raw.get("action")
        inputs = raw.get("inputs", {})
        if not isinstance(step_id, str) or not STEP_ID_RE.fullmatch(step_id) or step_id in seen:
            raise ValueError(f"Step {index + 1} has an invalid or duplicate id")
        if action not in ACTIONS:
            raise ValueError(f"Step {step_id} uses an unsupported action")
        if not isinstance(inputs, dict):
            raise ValueError(f"Step {step_id} inputs must be an object")
        rules = ACTIONS[action]
        keys = set(inputs)
        if not rules["required"].issubset(keys) or keys - rules["required"] - rules["optional"]:
            raise ValueError(f"Step {step_id} inputs do not match the {action} schema")
        if action == "dataset.assert_ready":
            dataset_id = inputs.get("dataset_id")
            if not isinstance(dataset_id, str) or not dataset_id.strip() or len(dataset_id) > 80:
                raise ValueError(f"Step {step_id} requires a valid dataset_id")
            expected_format = inputs.get("expected_format")
            if expected_format is not None and expected_format not in {"csv", "json", "jsonl"}:
                raise ValueError(f"Step {step_id} expected_format must be csv, json or jsonl")
        elif action == "experiment.enqueue":
            for field in ("model_id", "dataset_id"):
                value = inputs.get(field)
                if not isinstance(value, str) or not value.strip() or len(value) > 80:
                    raise ValueError(f"Step {step_id} requires a valid {field}")
            parameters = inputs.get("parameters", {})
            if not isinstance(parameters, dict):
                raise ValueError(f"Step {step_id} parameters must be an object")
            _encode(parameters, f"Step {step_id} parameters")
        else:
            message = inputs.get("message")
            level = inputs.get("level", "info")
            if not isinstance(message, str) or not message.strip() or len(message) > 2000:
                raise ValueError(f"Step {step_id} message must contain 1 to 2000 characters")
            if level not in {"info", "warning", "error"}:
                raise ValueError(f"Step {step_id} level must be info, warning or error")
        normalized.append({"id": step_id, "action": action, "inputs": inputs})
        seen.add(step_id)
    _encode(trigger_config, "Trigger configuration")
    _encode(normalized, "Workflow steps")
    return name, description, normalized


def create_workflow(project_id, created_by, name, description="", trigger_type="manual", trigger_config=None, steps=None):
    trigger_config = trigger_config or {}
    name, description, steps = validate_definition(name, description, trigger_type, trigger_config, steps)
    workflow_id = str(uuid.uuid4())
    now = _now()
    next_run_at = None
    if trigger_type == "schedule":
        next_run_at = _iso(now + timedelta(seconds=trigger_config["every_seconds"]))
    with _connection() as con:
        project = con.execute("SELECT id FROM foundry_projects WHERE id=?", (project_id,)).fetchone()
        if project is None:
            raise LookupError("Foundry project not found")
        con.execute(
            """INSERT INTO foundry_automation_workflows(
                id, project_id, created_by, name, description, trigger_type,
                trigger_config_json, steps_json, enabled, next_run_at, created_at, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,1,?,?,?)""",
            (workflow_id, project_id, created_by, name, description, trigger_type,
             _encode(trigger_config, "Trigger configuration"), _encode(steps, "Workflow steps"),
             next_run_at, _iso(now), _iso(now)),
        )
        row = con.execute("SELECT * FROM foundry_automation_workflows WHERE id=?", (workflow_id,)).fetchone()
    return _decode_workflow(row)


def get_workflow(workflow_id):
    with _connection() as con:
        row = con.execute("SELECT * FROM foundry_automation_workflows WHERE id=?", (workflow_id,)).fetchone()
    return _decode_workflow(row)


def list_workflows(project_id, limit=100):
    if not 1 <= limit <= 200:
        raise ValueError("Workflow list limit must be between 1 and 200")
    with _connection() as con:
        rows = con.execute(
            "SELECT * FROM foundry_automation_workflows WHERE project_id=? ORDER BY updated_at DESC LIMIT ?",
            (project_id, limit),
        ).fetchall()
    return [_decode_workflow(row) for row in rows]


def set_workflow_enabled(workflow_id, project_id, enabled):
    with _connection() as con:
        changed = con.execute(
            "UPDATE foundry_automation_workflows SET enabled=?, updated_at=? WHERE id=? AND project_id=?",
            (1 if enabled else 0, _iso(), workflow_id, project_id),
        ).rowcount
        if not changed:
            return None
        row = con.execute("SELECT * FROM foundry_automation_workflows WHERE id=?", (workflow_id,)).fetchone()
    return _decode_workflow(row)


def _queue_run(con, workflow, trigger_type, payload, idempotency_key):
    if not isinstance(idempotency_key, str) or not idempotency_key.strip() or len(idempotency_key) > 180:
        raise ValueError("Workflow run idempotency key must contain 1 to 180 characters")
    existing = con.execute(
        "SELECT * FROM foundry_automation_runs WHERE workflow_id=? AND idempotency_key=?",
        (workflow["id"], idempotency_key),
    ).fetchone()
    if existing is not None:
        return _decode_run(existing)
    run_id = str(uuid.uuid4())
    now = _iso()
    con.execute(
        """INSERT INTO foundry_automation_runs(
            id, workflow_id, project_id, trigger_type, trigger_payload_json,
            idempotency_key, status, created_at, updated_at
        ) VALUES(?,?,?,?,?,?,'queued',?,?)""",
        (run_id, workflow["id"], workflow["project_id"], trigger_type,
         _encode(payload, "Trigger payload"), idempotency_key, now, now),
    )
    row = con.execute("SELECT * FROM foundry_automation_runs WHERE id=?", (run_id,)).fetchone()
    return _decode_run(row)


def queue_manual_run(workflow_id, project_id, requested_by, idempotency_key=None):
    with _connection() as con:
        workflow = con.execute(
            "SELECT * FROM foundry_automation_workflows WHERE id=? AND project_id=? AND enabled=1",
            (workflow_id, project_id),
        ).fetchone()
        if workflow is None:
            raise LookupError("Enabled workflow not found in this project")
        if workflow["trigger_type"] != "manual":
            raise ValueError("Only manual-trigger workflows can be started manually")
        item = dict(workflow)
        return _queue_run(
            con, item, "manual",
            {"requested_by": requested_by},
            idempotency_key or f"manual:{uuid.uuid4()}",
        )


def trigger_event(event_type, project_id, payload=None, idempotency_key=None):
    if event_type not in EVENT_TYPES:
        return []
    payload = payload or {}
    if not isinstance(payload, dict):
        raise ValueError("Event payload must be an object")
    queued = []
    with _connection() as con:
        rows = con.execute(
            """SELECT * FROM foundry_automation_workflows
               WHERE project_id=? AND trigger_type='event' AND enabled=1""",
            (project_id,),
        ).fetchall()
        for row in rows:
            workflow = dict(row)
            config = json.loads(workflow["trigger_config_json"])
            if config.get("event_type") != event_type:
                continue
            key = idempotency_key or hashlib.sha256(_encode(payload, "Event payload").encode()).hexdigest()
            queued.append(_queue_run(
                con, workflow, "event",
                {"event_type": event_type, **payload},
                f"event:{event_type}:{key}",
            ))
    return queued


def queue_due_schedules(limit=50):
    if not 1 <= limit <= 200:
        raise ValueError("Schedule tick limit must be between 1 and 200")
    now = _now()
    queued = []
    con = _connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        rows = con.execute(
            """SELECT * FROM foundry_automation_workflows
               WHERE trigger_type='schedule' AND enabled=1 AND next_run_at IS NOT NULL AND next_run_at<=?
               ORDER BY next_run_at, id LIMIT ?""",
            (_iso(now), limit),
        ).fetchall()
        for row in rows:
            workflow = dict(row)
            config = json.loads(workflow["trigger_config_json"])
            due = workflow["next_run_at"]
            interval = config["every_seconds"]
            queued.append(_queue_run(
                con, workflow, "schedule",
                {"scheduled_for": due},
                f"schedule:{due}",
            ))
            next_at = _iso(now + timedelta(seconds=interval))
            con.execute(
                "UPDATE foundry_automation_workflows SET next_run_at=?, updated_at=? WHERE id=? AND next_run_at=?",
                (next_at, _iso(now), workflow["id"], due),
            )
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return queued


def list_workflow_runs(workflow_id, project_id, limit=50):
    if not 1 <= limit <= 200:
        raise ValueError("Workflow run limit must be between 1 and 200")
    with _connection() as con:
        rows = con.execute(
            """SELECT * FROM foundry_automation_runs
               WHERE workflow_id=? AND project_id=? ORDER BY created_at DESC LIMIT ?""",
            (workflow_id, project_id, limit),
        ).fetchall()
    return [_decode_run(row) for row in rows]


def get_workflow_run(run_id, project_id=None):
    with _connection() as con:
        if project_id is None:
            row = con.execute("SELECT * FROM foundry_automation_runs WHERE id=?", (run_id,)).fetchone()
        else:
            row = con.execute(
                "SELECT * FROM foundry_automation_runs WHERE id=? AND project_id=?",
                (run_id, project_id),
            ).fetchone()
        steps = con.execute(
            "SELECT * FROM foundry_automation_step_results WHERE automation_run_id=? ORDER BY started_at, step_id",
            (run_id,),
        ).fetchall() if row is not None else []
        events = con.execute(
            "SELECT * FROM foundry_automation_events WHERE automation_run_id=? ORDER BY id",
            (run_id,),
        ).fetchall() if row is not None else []
    item = _decode_run(row)
    if item is None:
        return None
    item["steps"] = [
        {**dict(step), "output": json.loads(step["output_json"]) if step["output_json"] else None}
        for step in steps
    ]
    item["events"] = [
        {**dict(event), "metadata": json.loads(event["metadata_json"])}
        for event in events
    ]
    return item


def _assert_automation_lease(con, run_id, worker_id, lease_token):
    row = con.execute("SELECT * FROM foundry_automation_runs WHERE id=?", (run_id,)).fetchone()
    if row is None:
        raise LookupError("Automation run not found")
    if row["status"] != "running":
        raise ValueError("Automation run is not running")
    if row["worker_id"] != worker_id:
        raise PermissionError("Automation run is owned by another worker")
    if not isinstance(lease_token, str) or not row["lease_token"] or not hmac.compare_digest(row["lease_token"], lease_token):
        raise PermissionError("Automation worker lease token is invalid")
    if row["lease_expires_at"] and row["lease_expires_at"] <= _iso():
        raise PermissionError("Automation worker lease has expired")
    return row


def claim_next_automation_run(worker_id, lease_seconds=DEFAULT_LEASE_SECONDS):
    worker_id = (worker_id or "").strip()
    if not worker_id or len(worker_id) > 120:
        raise ValueError("Worker ID is required and must be at most 120 characters")
    if isinstance(lease_seconds, bool) or not isinstance(lease_seconds, int) or not MIN_LEASE_SECONDS <= lease_seconds <= MAX_LEASE_SECONDS:
        raise ValueError(f"Automation lease must be between {MIN_LEASE_SECONDS} and {MAX_LEASE_SECONDS} seconds")
    now = _now()
    expires = now + timedelta(seconds=lease_seconds)
    lease_token = secrets.token_urlsafe(32)
    con = _connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute(
            "SELECT id FROM foundry_automation_runs WHERE status='queued' ORDER BY created_at, id LIMIT 1"
        ).fetchone()
        if row is None:
            con.commit()
            return None
        changed = con.execute(
            """UPDATE foundry_automation_runs
               SET status='running', worker_id=?, attempt=attempt+1, lease_token=?,
                   lease_expires_at=?, started_at=COALESCE(started_at, ?), updated_at=?
               WHERE id=? AND status='queued'""",
            (worker_id, lease_token, _iso(expires), _iso(now), _iso(now), row["id"]),
        ).rowcount
        con.commit()
        if changed != 1:
            return None
        claimed = get_workflow_run(row["id"])
        claimed["lease_token"] = lease_token
        return claimed
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def _event(con, run_id, level, message, metadata=None):
    con.execute(
        """INSERT INTO foundry_automation_events(
            automation_run_id, level, message, metadata_json, created_at
        ) VALUES(?,?,?,?,?)""",
        (run_id, level, message[:2000], _encode(metadata or {}, "Automation event metadata"), _iso()),
    )


def _execute_step(project_id, automation_run_id, step):
    from app.services import foundry_datasets
    from app.services import foundry
    from app.services import foundry_runs

    inputs = step["inputs"]
    action = step["action"]
    if action == "dataset.assert_ready":
        dataset = foundry_datasets.get_dataset(inputs["dataset_id"])
        if dataset is None or dataset["project_id"] != project_id:
            raise LookupError("Dataset not found in the workflow project")
        if dataset["status"] != "ready":
            raise ValueError("Dataset is not ready for training")
        expected = inputs.get("expected_format")
        if expected and dataset["format"] != expected:
            raise ValueError("Dataset format did not match the workflow requirement")
        return {
            "dataset_id": dataset["id"],
            "status": dataset["status"],
            "format": dataset["format"],
            "row_count": dataset["row_count"],
            "column_count": dataset["column_count"],
        }

    if action == "experiment.enqueue":
        model = foundry.get_model(inputs["model_id"])
        dataset = foundry_datasets.get_dataset(inputs["dataset_id"])
        if model is None or model.get("project_id") != project_id:
            raise LookupError("Model not found in the workflow project")
        if dataset is None or dataset.get("project_id") != project_id:
            raise LookupError("Dataset not found in the workflow project")
        run = foundry_runs.create_run(
            model_id=inputs["model_id"],
            dataset_id=inputs["dataset_id"],
            parameters=inputs.get("parameters", {}),
            idempotency_key=f"automation:{automation_run_id}:{step['id']}",
        )
        return {"experiment_run_id": run["id"], "status": run["status"]}

    if action == "notification.emit":
        return {
            "level": inputs.get("level", "info"),
            "message": inputs["message"],
            "recorded": True,
        }

    raise ValueError("Unsupported automation action")


def execute_automation_run(run_id, worker_id, lease_token):
    con = _connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        run = _assert_automation_lease(con, run_id, worker_id, lease_token)
        workflow = con.execute(
            "SELECT * FROM foundry_automation_workflows WHERE id=?",
            (run["workflow_id"],),
        ).fetchone()
        if workflow is None:
            raise LookupError("Automation workflow no longer exists")
        workflow_item = _decode_workflow(workflow)
        project_id = run["project_id"]
        existing_results = {
            row["step_id"]: row for row in con.execute(
                "SELECT * FROM foundry_automation_step_results WHERE automation_run_id=?",
                (run_id,),
            ).fetchall()
        }
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

    results = {}
    try:
        for step in workflow_item["steps"]:
            prior = existing_results.get(step["id"])
            if prior and prior["status"] == "succeeded":
                results[step["id"]] = json.loads(prior["output_json"]) if prior["output_json"] else {}
                continue
            # Verify ownership and expiry before each side effect.
            with _connection() as check:
                _assert_automation_lease(check, run_id, worker_id, lease_token)
            started = _iso()
            with _connection() as write:
                _event(write, run_id, "info", f"Started step {step['id']}", {"action": step["action"]})
                write.execute(
                    """INSERT INTO foundry_automation_step_results(
                        id, automation_run_id, step_id, action, status, started_at
                    ) VALUES(?,?,?,?,?,?)
                    ON CONFLICT(automation_run_id, step_id) DO UPDATE SET
                        action=excluded.action, status='running', error=NULL,
                        started_at=excluded.started_at, finished_at=NULL""",
                    (str(uuid.uuid4()), run_id, step["id"], step["action"], "running", started),
                )
            try:
                output = _execute_step(project_id, run_id, step)
                with _connection() as write:
                    _assert_automation_lease(write, run_id, worker_id, lease_token)
                    write.execute(
                        """UPDATE foundry_automation_step_results
                           SET status='succeeded', output_json=?, error=NULL, finished_at=?
                           WHERE automation_run_id=? AND step_id=?""",
                        (_encode(output, "Step result"), _iso(), run_id, step["id"]),
                    )
                    _event(write, run_id, "info", f"Completed step {step['id']}", {"action": step["action"]})
                results[step["id"]] = output
            except Exception as exc:
                with _connection() as write:
                    write.execute(
                        """UPDATE foundry_automation_step_results
                           SET status='failed', error=?, finished_at=?
                           WHERE automation_run_id=? AND step_id=?""",
                        (str(exc)[:2000], _iso(), run_id, step["id"]),
                    )
                    _event(write, run_id, "error", f"Failed step {step['id']}", {"error": str(exc)[:1000]})
                raise

        con = _connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            _assert_automation_lease(con, run_id, worker_id, lease_token)
            con.execute(
                """UPDATE foundry_automation_runs
                   SET status='succeeded', result_json=?, error=NULL, finished_at=?,
                       updated_at=?, lease_token=NULL, lease_expires_at=NULL
                   WHERE id=? AND status='running' AND worker_id=? AND lease_token=?""",
                (_encode(results, "Automation result"), _iso(), _iso(), run_id, worker_id, lease_token),
            )
            _event(con, run_id, "info", "Automation completed", {"steps_completed": len(results)})
            con.commit()
        finally:
            con.close()
    except Exception as exc:
        con = _connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT * FROM foundry_automation_runs WHERE id=?", (run_id,)).fetchone()
            if row is not None and row["status"] == "running" and row["worker_id"] == worker_id and row["lease_token"] == lease_token:
                con.execute(
                    """UPDATE foundry_automation_runs
                       SET status='failed', error=?, finished_at=?, updated_at=?,
                           lease_token=NULL, lease_expires_at=NULL
                       WHERE id=?""",
                    (str(exc)[:2000], _iso(), _iso(), run_id),
                )
                _event(con, run_id, "error", "Automation failed", {"error": str(exc)[:1000]})
            con.commit()
        finally:
            con.close()
        raise
    return get_workflow_run(run_id)


def recover_expired_automation_runs(max_attempts=MAX_AUTOMATION_ATTEMPTS):
    if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or not 1 <= max_attempts <= 10:
        raise ValueError("Maximum automation attempts must be between 1 and 10")
    now = _iso()
    con = _connect()
    requeued = failed = 0
    try:
        con.execute("BEGIN IMMEDIATE")
        rows = con.execute(
            """SELECT id, attempt FROM foundry_automation_runs
               WHERE status='running' AND lease_expires_at IS NOT NULL AND lease_expires_at<=?""",
            (now,),
        ).fetchall()
        for row in rows:
            if row["attempt"] >= max_attempts:
                con.execute(
                    """UPDATE foundry_automation_runs
                       SET status='failed', error='Automation worker lease expired after maximum attempts',
                           finished_at=?, updated_at=?, worker_id=NULL, lease_token=NULL, lease_expires_at=NULL
                       WHERE id=? AND status='running'""",
                    (now, now, row["id"]),
                )
                failed += 1
            else:
                con.execute(
                    """UPDATE foundry_automation_runs
                       SET status='queued', error='Automation worker lease expired; run requeued',
                           updated_at=?, worker_id=NULL, lease_token=NULL, lease_expires_at=NULL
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
