import sqlite3
from datetime import datetime, timedelta, timezone

import app.services.jobs as jobs


def test_list_jobs_expires_orphaned_queued_jobs(tmp_path, monkeypatch):
    database_path = tmp_path / "jobs.db"
    monkeypatch.setattr(jobs, "DATABASE_PATH", database_path)
    stale = jobs.create_job("A stale test generation", "huggingface_space")
    fresh = jobs.create_job("A fresh test generation", "huggingface_space")
    old = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    with sqlite3.connect(database_path) as con:
        con.execute("UPDATE jobs SET created_at=? WHERE id=?", (old, stale["id"]))
    rows = {item["id"]: item for item in jobs.list_jobs()}
    assert rows[stale["id"]]["status"] == "failed"
    assert rows[stale["id"]]["error"].startswith("StaleQueueError:")
    assert rows[fresh["id"]]["status"] == "queued"
