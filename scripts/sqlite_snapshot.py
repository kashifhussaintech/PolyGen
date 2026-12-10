"""Create or restore a PolyGen metadata snapshot into a new database file."""
import argparse
import os
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile


def snapshot(source: Path, destination: Path):
    """Publish a complete, verified SQLite backup without replacing existing data."""
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        staged = Path(tmp) / "snapshot.db"
        with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as src:
            with closing(sqlite3.connect(staged)) as dst:
                src.backup(dst)
                dst.execute("PRAGMA journal_mode=DELETE")
                if dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise ValueError("Snapshot failed SQLite integrity check")
        staged.chmod(0o600)
        os.link(staged, destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path, help="new file in an existing directory")
    args = parser.parse_args()
    snapshot(args.source, args.destination)
