import sqlite3
import uuid
from datetime import datetime, timezone
from app.core.config import DATABASE_PATH

def _connect():
    con = sqlite3.connect(DATABASE_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("""CREATE TABLE IF NOT EXISTS jobs (
        id TEXT PRIMARY KEY, prompt TEXT NOT NULL, status TEXT NOT NULL,
        provider TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        message TEXT, asset_id TEXT, error TEXT
    )""")
    # Upgrade databases created by the first scaffold.
    cols = {row[1] for row in con.execute("PRAGMA table_info(jobs)").fetchall()}
    for name, definition in [("updated_at", "TEXT"), ("asset_id", "TEXT"), ("error", "TEXT")]:
        if name not in cols:
            con.execute(f"ALTER TABLE jobs ADD COLUMN {name} {definition}")
    con.commit()
    return con

def create_job(prompt: str, provider: str):
    now = datetime.now(timezone.utc).isoformat()
    job = {"id": str(uuid.uuid4()), "prompt": prompt.strip(), "status": "queued",
           "provider": provider, "created_at": now, "updated_at": now,
           "message": "Job accepted and waiting for a GPU worker.", "asset_id": None, "error": None}
    with _connect() as con:
        con.execute("INSERT INTO jobs (id,prompt,status,provider,created_at,updated_at,message,asset_id,error) VALUES (?,?,?,?,?,?,?,?,?)",
                    tuple(job[k] for k in ("id","prompt","status","provider","created_at","updated_at","message","asset_id","error")))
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

def list_jobs():
    with _connect() as con:
        rows = con.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT 50").fetchall()
    return [dict(row) for row in rows]
