#!/usr/bin/env python
"""Legacy user_id backfill migration for PolyGen.

Assigns the owner's user_id to all legacy jobs and assets with NULL user_id.

Usage:
  python migrate_legacy_user_id.py --dry-run                    # Safe preview
  python migrate_legacy_user_id.py --confirm --owner-id <uuid>  # Execute
"""
import argparse
import json
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path


def get_db_path():
    return Path(__file__).resolve().parents[0] / "data" / "polygen.db"


def get_backup_dir():
    return Path(__file__).resolve().parents[0] / "data"


def create_backup(db_path: Path) -> Path:
    """Create a verified SQLite backup using the backup API (handles WAL)."""
    timestamp = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    backup_path = db_path.with_suffix(f".backup-{timestamp}")
    # Use SQLite's backup API for consistent snapshot even in WAL mode
    src = sqlite3.connect(str(db_path))
    dst = sqlite3.connect(str(backup_path))
    src.backup(dst)
    dst.close()
    src.close()
    # Verify integrity
    chk = sqlite3.connect(str(backup_path))
    result = chk.execute("PRAGMA integrity_check;").fetchone()[0]
    chk.close()
    if result != "ok":
        backup_path.unlink(missing_ok=True)
        raise RuntimeError(f"Backup integrity check failed: {result}")
    print(f"Backup created and verified: {backup_path}")
    return backup_path


def get_counts(conn: sqlite3.Connection, owner_id: str) -> dict:
    """Return counts of rows to be changed."""
    c = conn.cursor()
    # Jobs with NULL user_id
    c.execute("SELECT COUNT(*) FROM jobs WHERE user_id IS NULL")
    jobs_null = c.fetchone()[0]
    # Jobs already owned by owner_id
    c.execute("SELECT COUNT(*) FROM jobs WHERE user_id = ?", (owner_id,))
    jobs_owned = c.fetchone()[0]
    # Assets with NULL user_id
    c.execute("SELECT COUNT(*) FROM assets WHERE user_id IS NULL")
    assets_null = c.fetchone()[0]
    # Assets already owned by owner_id
    c.execute("SELECT COUNT(*) FROM assets WHERE user_id = ?", (owner_id,))
    assets_owned = c.fetchone()[0]
    return {
        "jobs_null": jobs_null,
        "jobs_owned": jobs_owned,
        "assets_null": assets_null,
        "assets_owned": assets_owned,
    }


def get_sample_ids(conn: sqlite3.Connection, limit: int = 10) -> dict:
    """Get sample IDs for preview."""
    c = conn.cursor()
    c.execute("SELECT id, created_at FROM jobs WHERE user_id IS NULL ORDER BY created_at DESC LIMIT ?", (limit,))
    jobs = [dict(row) for row in c.fetchall()]
    c.execute("SELECT id, created_at FROM assets WHERE user_id IS NULL ORDER BY created_at DESC LIMIT ?", (limit,))
    assets = [dict(row) for row in c.fetchall()]
    return {"jobs": jobs, "assets": assets}


def get_all_null_ids(conn: sqlite3.Connection) -> dict:
    """Get ALL IDs that will be changed (for rollback log)."""
    c = conn.cursor()
    c.execute("SELECT id FROM jobs WHERE user_id IS NULL")
    jobs = [row[0] for row in c.fetchall()]
    c.execute("SELECT id FROM assets WHERE user_id IS NULL")
    assets = [row[0] for row in c.fetchall()]
    return {"jobs": jobs, "assets": assets}


def run_migration(conn: sqlite3.Connection, owner_id: str, ids: dict) -> dict:
    """Execute the backfill in a single transaction. Returns counts."""
    c = conn.cursor()
    c.execute("BEGIN")
    try:
        c.execute("UPDATE jobs SET user_id = ? WHERE user_id IS NULL", (owner_id,))
        jobs_changed = c.rowcount
        c.execute("UPDATE assets SET user_id = ? WHERE user_id IS NULL", (owner_id,))
        assets_changed = c.rowcount
        c.execute("COMMIT")
    except Exception:
        c.execute("ROLLBACK")
        raise
    return {"jobs_changed": jobs_changed, "assets_changed": assets_changed}


def write_migration_log(log_path: Path, owner_id: str, ids: dict, result: dict):
    """Persist migration log for rollback."""
    log = {
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "owner_id": owner_id,
        "jobs_changed": result["jobs_changed"],
        "assets_changed": result["assets_changed"],
        "job_ids": ids["jobs"],
        "asset_ids": ids["assets"],
        "original_user_id": None,  # always NULL
    }
    log_path.write_text(json.dumps(log, indent=2))
    print(f"Migration log written: {log_path}")


def verify_post_migration(conn: sqlite3.Connection, owner_id: str) -> dict:
    """Verify the migration results."""
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM jobs WHERE user_id = ?", (owner_id,))
    jobs = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM assets WHERE user_id = ?", (owner_id,))
    assets = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM jobs WHERE user_id IS NULL")
    jobs_null = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM assets WHERE user_id IS NULL")
    assets_null = c.fetchone()[0]
    return {
        "jobs_with_owner": jobs,
        "assets_with_owner": assets,
        "jobs_still_null": jobs_null,
        "assets_still_null": assets_null,
    }


def main():
    parser = argparse.ArgumentParser(description="Backfill legacy user_id for jobs and assets")
    parser.add_argument("--dry-run", action="store_true", help="Preview changes without writing")
    parser.add_argument("--confirm", action="store_true", help="Actually execute the migration")
    parser.add_argument("--owner-id", required=True, help="Target owner user_id (from pg_owner)")
    args = parser.parse_args()

    if not args.dry_run and not args.confirm:
        parser.error("Either --dry-run or --confirm is required")

    db_path = get_db_path()
    if not db_path.exists():
        sys.exit(f"Database not found: {db_path}")

    owner_id = args.owner_id
    print(f"Target database: {db_path}")
    print(f"Target owner_id: {owner_id}")
    print(f"Mode: {'DRY RUN' if args.dry_run else 'EXECUTE'}")

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row

    try:
        counts = get_counts(conn, owner_id)
        print("\n--- Current State ---")
        print(f"Jobs with NULL user_id:       {counts['jobs_null']}")
        print(f"Jobs already owned by owner:  {counts['jobs_owned']}")
        print(f"Assets with NULL user_id:     {counts['assets_null']}")
        print(f"Assets already owned by owner: {counts['assets_owned']}")

        samples = get_sample_ids(conn)
        print("\n--- Sample IDs to be changed (latest 10) ---")
        if samples["jobs"]:
            print("Jobs:")
            for j in samples["jobs"]:
                print(f"  {j['id']}  ({j['created_at']})")
        if samples["assets"]:
            print("Assets:")
            for a in samples["assets"]:
                print(f"  {a['id']}  ({a['created_at']})")

        total_affected = counts["jobs_null"] + counts["assets_null"]
        print(f"\nTotal rows to update: {total_affected}")

        if args.dry_run:
            print("\n=== DRY RUN COMPLETE — No changes made ===")
            return

        # Execute migration
        print("\n--- Creating backup ---")
        backup_path = create_backup(db_path)

        print("\n--- Collecting all affected IDs for rollback log ---")
        ids = get_all_null_ids(conn)

        print("\n--- Running migration ---")
        result = run_migration(conn, owner_id, ids)

        print("\n--- Verifying results ---")
        verify = verify_post_migration(conn, owner_id)
        print(f"Jobs now with owner_id:   {verify['jobs_with_owner']} (was {counts['jobs_owned']})")
        print(f"Assets now with owner_id: {verify['assets_with_owner']} (was {counts['assets_owned']})")
        print(f"Jobs still NULL:          {verify['jobs_still_null']}")
        print(f"Assets still NULL:        {verify['assets_still_null']}")

        log_path = Path(__file__).resolve().parents[0] / "data" / "migration_log.json"
        write_migration_log(log_path, owner_id, ids, result)

        print("\n=== MIGRATION COMPLETE ===")
        print(f"Backup: {backup_path}")
        print(f"Log:    {log_path}")
        print("\nTo verify in API:")
        print("  GET /api/jobs (owner token) — should list all jobs")
        print("  GET /api/assets (owner token) — should list all assets")
        print("  GET /api/assets/{id}/download — should work for old assets")

    finally:
        conn.close()


if __name__ == "__main__":
    main()