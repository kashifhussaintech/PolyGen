import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from app.core.config import DATABASE_PATH

def _connect():
    con = sqlite3.connect(DATABASE_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("""CREATE TABLE IF NOT EXISTS jobs (
        id TEXT PRIMARY KEY, prompt TEXT NOT NULL, status TEXT NOT NULL,
        provider TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        message TEXT, asset_id TEXT, error TEXT,
        input_type TEXT NOT NULL DEFAULT 'text', image_filename TEXT,
        image_content_type TEXT, image_size_bytes INTEGER
    )""")
    # Upgrade databases created by the first scaffold without losing existing rows.
    cols = {row[1] for row in con.execute("PRAGMA table_info(jobs)").fetchall()}
    for name, definition in [
        ("updated_at", "TEXT"),
        ("asset_id", "TEXT"),
        ("error", "TEXT"),
        ("input_type", "TEXT NOT NULL DEFAULT 'text'"),
        ("image_filename", "TEXT"),
        ("image_content_type", "TEXT"),
        ("image_size_bytes", "INTEGER"),
    ]:
        if name not in cols:
            con.execute(f"ALTER TABLE jobs ADD COLUMN {name} {definition}")
    con.commit()
    return con

def create_job(
    prompt: str,
    provider: str,
    *,
    input_type: str = "text",
    image_filename: str | None = None,
    image_content_type: str | None = None,
    image_size_bytes: int | None = None,
):
    now = datetime.now(timezone.utc).isoformat()
    job = {"id": str(uuid.uuid4()), "prompt": prompt.strip(), "status": "queued",
           "provider": provider, "created_at": now, "updated_at": now,
           "message": "Job accepted and waiting for a GPU worker.", "asset_id": None, "error": None,
           "input_type": input_type, "image_filename": image_filename,
           "image_content_type": image_content_type, "image_size_bytes": image_size_bytes}
    columns = ("id","prompt","status","provider","created_at","updated_at","message","asset_id","error",
               "input_type","image_filename","image_content_type","image_size_bytes")
    with _connect() as con:
        con.execute(f"INSERT INTO jobs ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})",
                    tuple(job[k] for k in columns))
    return job

def update_job(job_id: str, **fields):
    allowed = {"status", "message", "asset_id", "error"}
    updates = {k:v for k,v in fields.items() if k in allowed}
    if not updates: return get_job(job_id)
    updates["updated_at"] = datetime.now(timezone.utc).isoformat()
    sql = ", ".join(f"{key}=?" for key in updates)
    with _connect() as con:
        con.execute(f"UPDATE jobs SET {sql} WHERE id=?", (*updates.values(), job_id))
    return get_job(job_id)

def get_job(job_id: str):
    with _connect() as con:
        row = con.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    return dict(row) if row else None

def _expire_stale_queued_jobs():
    now = datetime.now(timezone.utc)
    cutoff = (now - timedelta(minutes=15)).isoformat()
    with _connect() as con:
        con.execute(
            """UPDATE jobs
               SET status='failed', updated_at=?, message=?, error=?
               WHERE status='queued' AND created_at < ?""",
            (
                now.isoformat(),
                "This job never started. The API may have restarted before its in-process background task ran. Submit a new generation request.",
                "StaleQueueError: queued for more than 15 minutes without entering running state.",
                cutoff,
            ),
        )


def list_jobs():
    _expire_stale_queued_jobs()
    with _connect() as con:
        rows = con.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT 50").fetchall()
    return [dict(row) for row in rows]
