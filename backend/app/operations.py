"""Local operator checks and SQLite snapshots. No external provider calls."""
import argparse
from contextlib import closing
import logging
import os
from pathlib import Path
import sqlite3
import tempfile
import time

log = logging.getLogger("polygen.operations")


def _open(path: Path, mode: str):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=" + mode, uri=True, timeout=0.25)


def _owner_present(db):
    return db.execute("""
        SELECT 1 FROM pg_owner o JOIN auth_users u ON o.user_id=u.id
        WHERE o.singleton=1 AND u.status='active'
    """).fetchone() is not None


def ready(database: Path, storage: Path) -> bool:
    stage = "database"
    try:
        with closing(_open(database, "rw")) as db:
            if not _owner_present(db):
                log.warning("Readiness failed: no active owner")
                return False
        stage = "asset storage"
        with tempfile.NamedTemporaryFile(dir=storage, prefix=".probe-") as probe:
            probe.write(b"ok")
            probe.flush()
        return True
    except (OSError, sqlite3.Error) as exc:
        log.warning("Readiness failed at %s (%s)", stage, type(exc).__name__)
        return False


def verify(path: Path):
    with closing(_open(path, "ro")) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("SQLite integrity check failed")
        if not _owner_present(db):
            raise ValueError("No active PolyGen owner in snapshot")


def snapshot(database: Path, destination: Path):
    """Publish a verified standalone file without replacing an existing backup."""
    deadline = time.monotonic() + 120

    def progress(status, remaining, total):
        if time.monotonic() > deadline:
            raise TimeoutError("Snapshot time limit exceeded")

    with closing(_open(database, "ro")) as source:
        with tempfile.TemporaryDirectory(dir=destination.parent) as folder:
            staged = Path(folder) / "snapshot.db"
            staged.touch(mode=0o600, exist_ok=False)
            with closing(_open(staged, "rw")) as target:
                source.backup(target, pages=256, progress=progress)
                target.execute("PRAGMA journal_mode=DELETE")
            verify(staged)
            os.link(staged, destination)


def main():
    parser = argparse.ArgumentParser(description="PolyGen metadata maintenance")
    parser.add_argument("action", choices=["snapshot", "verify"])
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "snapshot":
            from app.core.config import DATABASE_PATH
            snapshot(DATABASE_PATH, args.path)
        else:
            verify(args.path)
    except (OSError, sqlite3.Error, ValueError) as exc:
        parser.exit(1, f"Operation failed ({type(exc).__name__}): {exc}\n")
    print("Metadata integrity and active owner verified.")


if __name__ == "__main__":
    main()
