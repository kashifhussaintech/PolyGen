from contextlib import closing
import sqlite3

import pytest

from app.operations import ready, snapshot, verify


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "studio #1.db"
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            CREATE TABLE pg_owner(singleton INTEGER PRIMARY KEY, user_id TEXT);
            CREATE TABLE auth_users(id TEXT PRIMARY KEY, status TEXT);
            INSERT INTO pg_owner VALUES(1, 'test');
            INSERT INTO auth_users VALUES('test', 'active');
        """)
    return path


def test_readiness_endpoint(database, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app import main

    monkeypatch.setattr(main, "DATABASE_PATH", database)
    monkeypatch.setattr(main, "STORAGE_DIR", tmp_path)
    with TestClient(main.app) as client:
        assert client.get("/api/ready").json() == {"status": "ready"}
        database.unlink()
        result = client.get("/api/ready")
        assert result.status_code == 503
        assert result.headers["cache-control"] == "no-store"
        assert result.json() == {"status": "unavailable"}
        assert client.get("/api/health").json() == "ok"
        assert not database.exists()


def test_missing_storage_and_disabled_owner(database, tmp_path):
    assert ready(database, tmp_path)
    assert not list(tmp_path.glob(".probe-*"))
    assert not ready(database, tmp_path / "missing")
    with closing(sqlite3.connect(database)) as db:
        db.execute("UPDATE auth_users SET status='disabled'")
        db.commit()
    assert not ready(database, tmp_path)
    dest = tmp_path / "disabled.db"
    with pytest.raises(ValueError):
        snapshot(database, dest)
    assert not dest.exists()


def test_snapshot_includes_committed_wal_and_preserves_existing_file(database, tmp_path):
    dest = tmp_path / "copy.db"
    with closing(sqlite3.connect(database)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE jobs(id INTEGER)")
        db.execute("INSERT INTO jobs VALUES(42)")
        db.commit()
        db.execute("INSERT INTO jobs VALUES(43)")
        snapshot(database, dest)
        db.rollback()
    database.unlink()
    verify(dest)
    with closing(sqlite3.connect(dest)) as restored:
        assert restored.execute("SELECT id FROM jobs").fetchall() == [(42,)]


def test_never_replace_existing_backup(database, tmp_path):
    dest = tmp_path / "existing.db"
    dest.write_bytes(b"original")
    with pytest.raises(FileExistsError):
        snapshot(database, dest)
    assert dest.read_bytes() == b"original"
    with pytest.raises(sqlite3.DatabaseError):
        verify(dest)


def test_missing_source_never_created(tmp_path):
    source = tmp_path / "absent.db"
    with pytest.raises(sqlite3.Error):
        snapshot(source, tmp_path / "copy.db")
    assert not list(tmp_path.iterdir())
