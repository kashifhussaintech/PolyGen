import json
from datetime import datetime, timezone

from app.core.config import DATABASE_PATH
from app.core.sqlite import connect_database


def _ensure_assets_table(con):
    con.execute("""
        CREATE TABLE IF NOT EXISTS assets (
            id TEXT PRIMARY KEY,
            name TEXT,
            filename TEXT,
            format TEXT,
            created_at TEXT,
            size_bytes INTEGER,
            storage TEXT,
            object_key TEXT,
            user_id TEXT
        )
    """)

    con.execute("CREATE INDEX IF NOT EXISTS assets_recent ON assets(created_at DESC)")
    columns = {
        row[1] for row in con.execute("PRAGMA table_info(assets)").fetchall()
    }

    if "mesh_validation" not in columns:
        con.execute("ALTER TABLE assets ADD COLUMN mesh_validation TEXT")

    if "quality_report" not in columns:
        con.execute("ALTER TABLE assets ADD COLUMN quality_report TEXT")

    if "user_id" not in columns:
        con.execute("ALTER TABLE assets ADD COLUMN user_id TEXT")

    con.execute("CREATE INDEX IF NOT EXISTS assets_user ON assets(user_id, created_at DESC)")


def list_assets(user_id: str | None = None):
    with connect_database(DATABASE_PATH) as con:
        _ensure_assets_table(con)
        if user_id is not None:
            rows = con.execute(
                "SELECT * FROM assets WHERE user_id=? ORDER BY created_at DESC LIMIT 100", (user_id,)
            ).fetchall()
        else:
            rows = con.execute(
                "SELECT * FROM assets ORDER BY created_at DESC LIMIT 100"
            ).fetchall()

    assets = []
    for row in rows:
        asset = dict(row)
        raw_validation = asset.get("mesh_validation")

        if raw_validation:
            try:
                asset["mesh_validation"] = json.loads(raw_validation)
            except (TypeError, json.JSONDecodeError):
                asset["mesh_validation"] = None
        else:
            asset["mesh_validation"] = None

        raw_quality = asset.get("quality_report")
        if raw_quality:
            try:
                asset["quality_report"] = json.loads(raw_quality)
            except (TypeError, json.JSONDecodeError):
                asset["quality_report"] = None
        else:
            asset["quality_report"] = None

        assets.append(asset)

    return assets


def save_asset(asset: dict):
    validation = asset.get("mesh_validation")
    quality_report = asset.get("quality_report")

    with connect_database(DATABASE_PATH) as con:
        _ensure_assets_table(con)
        con.execute(
            """
            INSERT INTO assets (
                id, name, filename, format, created_at,
                size_bytes, storage, object_key, mesh_validation,
                quality_report, user_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                asset["id"],
                asset["name"],
                asset["filename"],
                asset["format"],
                datetime.now(timezone.utc).isoformat(),
                asset["size_bytes"],
                asset["storage"],
                asset.get("object_key"),
                json.dumps(validation) if validation is not None else None,
                json.dumps(quality_report) if quality_report is not None else None,
                asset.get("user_id"),
            ),
        )


def asset_location(asset_id: str, user_id: str | None = None) -> dict | None:
    """A download needs only the storage locator, even for older assets."""
    with connect_database(DATABASE_PATH) as con:
        _ensure_assets_table(con)
        if user_id is not None:
            row = con.execute("SELECT filename,storage,object_key FROM assets WHERE id=? AND user_id=?", (asset_id, user_id)).fetchone()
        else:
            row = con.execute("SELECT filename,storage,object_key FROM assets WHERE id=?", (asset_id,)).fetchone()
    return dict(row) if row else None
