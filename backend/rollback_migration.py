#!/usr/bin/env python
"""Rollback legacy user_id migration using migration_log.json.

Restores user_id = NULL ONLY for the exact IDs recorded in the log.
"""
import argparse
import json
import sys
from pathlib import Path
import sqlite3


def get_db_path():
    return Path(__file__).resolve().parents[0] / "data" / "polygen.db"


def main():
    parser = argparse.ArgumentParser(description="Rollback legacy user_id migration")
    parser.add_argument("--log", required=True, help="Path to migration_log.json")
    parser.add_argument("--confirm", action="store_true", help="Actually execute rollback")
    args = parser.parse_args()

    if not args.confirm:
        parser.error("--confirm is required to execute rollback")

    log_path = Path(args.log)
    if not log_path.exists():
        sys.exit(f"Log not found: {log_path}")

    with log_path.open() as f:
        log = json.load(f)

    owner_id = log["owner_id"]
    job_ids = log["job_ids"]
    asset_ids = log["asset_ids"]

    print(f"Rollback log: {log_path}")
    print(f"Timestamp:    {log['timestamp']}")
    print(f"Owner ID:     {owner_id}")
    print(f"Job IDs:      {len(job_ids)}")
    print(f"Asset IDs:    {len(asset_ids)}")

    db_path = get_db_path()
    if not db_path.exists():
        sys.exit(f"Database not found: {db_path}")

    conn = sqlite3.connect(str(db_path))
    try:
        c = conn.cursor()
        c.execute("BEGIN")
        try:
            if job_ids:
                placeholders = ",".join("?" * len(job_ids))
                c.execute(f"UPDATE jobs SET user_id = NULL WHERE id IN ({placeholders})", job_ids)
                jobs_rolled = c.rowcount
            else:
                jobs_rolled = 0

            if asset_ids:
                placeholders = ",".join("?" * len(asset_ids))
                c.execute(f"UPDATE assets SET user_id = NULL WHERE id IN ({placeholders})", asset_ids)
                assets_rolled = c.rowcount
            else:
                assets_rolled = 0

            c.execute("COMMIT")
        except Exception:
            c.execute("ROLLBACK")
            raise

        print(f"\nRollback complete:")
        print(f"  Jobs restored to NULL:   {jobs_rolled}")
        print(f"  Assets restored to NULL: {assets_rolled}")

        # Verify
        c.execute("SELECT COUNT(*) FROM jobs WHERE user_id = ?", (owner_id,))
        jobs_remaining = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM assets WHERE user_id = ?", (owner_id,))
        assets_remaining = c.fetchone()[0]
        print(f"\nRemaining with owner_id:")
        print(f"  Jobs:   {jobs_remaining}")
        print(f"  Assets: {assets_remaining}")

    finally:
        conn.close()


if __name__ == "__main__":
    main()