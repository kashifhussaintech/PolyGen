"""Tests for job and asset user-scoping - users must only see their own data.
These tests verify the service layer behavior directly."""
import pytest
from app.services import auth, jobs, assets
from app.core.sqlite import connect_database


@pytest.fixture
def shared_db(tmp_path, monkeypatch):
    """Create a shared database with two users."""
    db = tmp_path / "shared.db"
    monkeypatch.setattr(auth, "DATABASE_PATH", db)
    monkeypatch.setattr(jobs, "DATABASE_PATH", db)
    monkeypatch.setattr(assets, "DATABASE_PATH", db)
    monkeypatch.setattr(auth, "AUTH_JWT_SECRET", "test-secret-for-polygen-auth-" + "x" * 32)

    # Create two users
    tokens_a = auth.register_user("usera@example.test", "UserA-password-123!", "User A")
    tokens_b = auth.register_user("userb@example.test", "UserB-password-123!", "User B")

    return {
        "db": db,
        "user_a_id": tokens_a["user"]["id"],
        "user_b_id": tokens_b["user"]["id"],
    }


def test_jobs_currently_not_scoped_to_user(shared_db):
    """CURRENT BUG: Jobs are not scoped to user - User B sees User A's jobs."""
    user_a_id = shared_db["user_a_id"]
    user_b_id = shared_db["user_b_id"]

    # User A creates a job
    job = jobs.create_job("User A's private prompt", "huggingface_space")

    # User B lists jobs - currently sees User A's job (BUG)
    all_jobs = jobs.list_jobs()
    job_ids = [j["id"] for j in all_jobs]
    assert job["id"] in job_ids, "BUG CONFIRMED: User B can see User A's job"

    # User B gets User A's job by ID - currently succeeds (BUG)
    fetched = jobs.get_job(job["id"])
    assert fetched is not None, "BUG CONFIRMED: User B can fetch User A's job by ID"


def test_assets_currently_not_scoped_to_user(shared_db):
    """CURRENT BUG: Assets are not scoped to user - User B sees User A's assets."""
    user_a_id = shared_db["user_a_id"]
    user_b_id = shared_db["user_b_id"]

    # User A creates an asset
    asset = {
        "id": "test-asset-a",
        "name": "User A's Asset",
        "filename": "asset_a.glb",
        "format": "glb",
        "size_bytes": 1024,
        "storage": "local",
        "object_key": None,
        "mesh_validation": None,
        "quality_report": None,
    }
    assets.save_asset(asset)

    # User B lists assets - currently sees User A's asset (BUG)
    all_assets = assets.list_assets()
    asset_ids = [a["id"] for a in all_assets]
    assert "test-asset-a" in asset_ids, "BUG CONFIRMED: User B can see User A's asset"

    # User B gets User A's asset location - currently succeeds (BUG)
    location = assets.asset_location("test-asset-a")
    assert location is not None, "BUG CONFIRMED: User B can fetch User A's asset location"


# After the fix, these tests should pass:
def test_jobs_scoped_to_user_after_fix(shared_db):
    """EXPECTED BEHAVIOR AFTER FIX: Jobs are scoped to user."""
    # This will be implemented after adding user_id column and filtering
    pass


def test_assets_scoped_to_user_after_fix(shared_db):
    """EXPECTED BEHAVIOR AFTER FIX: Assets are scoped to user."""
    # This will be implemented after adding user_id column and filtering
    pass


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
