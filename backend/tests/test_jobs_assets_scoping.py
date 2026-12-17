"""Exercise owner-scoped reads against a shared, temporary SQLite database."""
import pytest

from app.core.sqlite import connect_database
from app.services import assets, jobs


@pytest.fixture
def shared_db(tmp_path, monkeypatch):
    db = tmp_path / "shared.db"
    monkeypatch.setattr(jobs, "DATABASE_PATH", db)
    monkeypatch.setattr(assets, "DATABASE_PATH", db)
    return db


@pytest.mark.parametrize("input_type", ["text", "image"])
def test_job_list_and_lookup_are_owner_scoped(shared_db, input_type):
    records = {
        owner: jobs.create_job("Private job", "huggingface_space", user_id=owner, input_type=input_type)
        for owner in ("alice", "bob", None)
    }
    for owner, other in (("alice", "bob"), ("bob", "alice")):
        own_id = records[owner]["id"]
        assert [row["id"] for row in jobs.list_jobs(user_id=owner)] == [own_id]
        assert jobs.get_job(own_id, user_id=owner)["input_type"] == input_type
        assert jobs.get_job(records[other]["id"], user_id=owner) is None
        assert jobs.get_job(records[None]["id"], user_id=owner) is None


@pytest.mark.parametrize("storage", ["local", "cloudflare_r2"])
def test_asset_list_and_download_location_are_owner_scoped(shared_db, storage):
    for asset_id, owner in (("first", "alice"), ("second", "bob"), ("legacy", None)):
        assets.save_asset({
            "id": asset_id,
            "name": "Model",
            "filename": f"{asset_id}.glb",
            "format": "glb",
            "size_bytes": 1024,
            "storage": storage,
            "object_key": f"models/{asset_id}.glb" if storage == "cloudflare_r2" else None,
            "user_id": owner,
        })

    for owner, own_id, other_id in (("alice", "first", "second"), ("bob", "second", "first")):
        assert [row["id"] for row in assets.list_assets(user_id=owner)] == [own_id]
        assert assets.asset_location(own_id, user_id=owner) == {
            "filename": f"{own_id}.glb",
            "storage": storage,
            "object_key": f"models/{own_id}.glb" if storage == "cloudflare_r2" else None,
        }
        assert assets.asset_location(other_id, user_id=owner) is None
        assert assets.asset_location("legacy", user_id=owner) is None


def test_schema_upgrade_preserves_legacy_rows_without_assigning_an_owner(shared_db):
    with connect_database(shared_db) as db:
        db.executescript("""
            CREATE TABLE jobs (id TEXT PRIMARY KEY, prompt TEXT, status TEXT,
                               provider TEXT, created_at TEXT, message TEXT);
            INSERT INTO jobs (id, status) VALUES ('old-job', 'succeeded');
            CREATE TABLE assets (id TEXT PRIMARY KEY, name TEXT, filename TEXT,
                                 format TEXT, created_at TEXT, size_bytes INTEGER,
                                 storage TEXT, object_key TEXT);
            INSERT INTO assets (id, filename) VALUES ('old-asset', 'old.glb');
        """)

    assert jobs.list_jobs(user_id="alice") == []
    assert assets.list_assets(user_id="alice") == []
    assert jobs.get_job("old-job", user_id="alice") is None
    assert assets.asset_location("old-asset", user_id="alice") is None
    with connect_database(shared_db) as db:
        assert db.execute("SELECT user_id FROM jobs WHERE id='old-job'").fetchone()[0] is None
        assert db.execute("SELECT user_id FROM assets WHERE id='old-asset'").fetchone()[0] is None
