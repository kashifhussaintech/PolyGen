import uuid
from datetime import datetime, timedelta, timezone

from app.core.config import DATABASE_PATH
from app.core.sqlite import connect_database


def _connect():
    con = connect_database(DATABASE_PATH)
    con.execute("""CREATE TABLE IF NOT EXISTS jobs (
        id TEXT PRIMARY KEY, prompt TEXT NOT NULL, status TEXT NOT NULL,
        provider TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        message TEXT, asset_id TEXT, error TEXT,
        input_type TEXT NOT NULL DEFAULT 'text', image_filename TEXT,
        image_content_type TEXT, image_size_bytes INTEGER, user_id TEXT
    )""")
    # Upgrade databases created by the first scaffold without losing existing rows.
    cols = {row[1] for row in con.execute("PRAGMA table_info(jobs)").fetchall()}
    for name, definition in [
        ("request_digest", "TEXT"),
        ("updated_at", "TEXT"),
        ("asset_id", "TEXT"),
        ("error", "TEXT"),
        ("input_type", "TEXT NOT NULL DEFAULT 'text'"),
        ("image_filename", "TEXT"),
        ("image_content_type", "TEXT"),
        ("image_size_bytes", "INTEGER"),
        ("user_id", "TEXT"),
    ]:
        if name not in cols:
            con.execute(f"ALTER TABLE jobs ADD COLUMN {name} {definition}")
    con.execute("CREATE INDEX IF NOT EXISTS jobs_recent ON jobs(created_at DESC)")
    con.execute("CREATE INDEX IF NOT EXISTS jobs_queued ON jobs(created_at) WHERE status='queued'")
    con.execute("CREATE INDEX IF NOT EXISTS jobs_user ON jobs(user_id, created_at DESC)")
    con.commit()
    return con


def create_job(
    prompt: str,
    provider: str,
    *,
    user_id: str | None = None,
    input_type: str = "text",
    image_filename: str | None = None,
    image_content_type: str | None = None,
    image_size_bytes: int | None = None,
    request_digest: str | None = None,
):
    now = datetime.now(timezone.utc).isoformat()
    job = {"id": str(uuid.uuid4()), "prompt": prompt.strip(), "status": "queued",
           "provider": provider, "created_at": now, "updated_at": now,
           "message": "Job accepted and waiting for a GPU worker.", "asset_id": None, "error": None,
           "input_type": input_type, "image_filename": image_filename,
           "image_content_type": image_content_type, "image_size_bytes": image_size_bytes,
           "user_id": user_id}
    columns = ("id","prompt","status","provider","created_at","updated_at","message","asset_id","error",
               "input_type","image_filename","image_content_type","image_size_bytes","user_id")
    with _connect() as con:
        if request_digest and user_id:
            # Serialize lookup and insert, including across simultaneous API processes.
            con.execute("BEGIN IMMEDIATE")
            _expire_stale_jobs(con)
            existing = con.execute(
                """SELECT * FROM jobs WHERE user_id=? AND input_type=? AND request_digest=?
                   AND status IN ('queued','running') AND updated_at>? LIMIT 1""",
                (user_id, input_type, request_digest,
                 (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat())
            ).fetchone()
            if existing:
                return {**dict(existing), "reused": True}
            job["request_digest"] = request_digest
            columns += ("request_digest",)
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
        con.execute(f"UPDATE jobs SET {sql} WHERE id=? AND status IN ('queued','running')", (*updates.values(), job_id))
        row = con.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    return dict(row) if row else None


def get_job(job_id: str, user_id: str | None = None):
    with _connect() as con:
        _expire_stale_jobs(con)
        if user_id is not None:
            row = con.execute("SELECT * FROM jobs WHERE id=? AND user_id=?", (job_id, user_id)).fetchone()
        else:
            row = con.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    return dict(row) if row else None


def _expire_stale_jobs(con):
    now = datetime.now(timezone.utc)
    # Match the request deduplication window. Never automatically resubmit inference.
    running_cutoff = (now - timedelta(minutes=30)).isoformat()
    if con.execute("SELECT 1 FROM jobs WHERE status='running' AND updated_at <= ? LIMIT 1", (running_cutoff,)).fetchone():
        con.execute(
            """UPDATE jobs SET status='failed', updated_at=?, message=?, error=?
               WHERE status='running' AND updated_at <= ?""",
            (now.isoformat(), "Generation stopped updating. Submit a new request to retry.",
             "Generation interrupted", running_cutoff),
        )
    cutoff = (now - timedelta(minutes=15)).isoformat()
    if con.execute("SELECT 1 FROM jobs WHERE status='queued' AND created_at < ? LIMIT 1", (cutoff,)).fetchone():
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


def list_jobs(user_id: str | None = None):
    with _connect() as con:
        _expire_stale_jobs(con)
        if user_id is not None:
            rows = con.execute("SELECT * FROM jobs WHERE user_id=? ORDER BY created_at DESC LIMIT 50", (user_id,)).fetchall()
        else:
            rows = con.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT 50").fetchall()
    return [dict(row) for row in rows]
