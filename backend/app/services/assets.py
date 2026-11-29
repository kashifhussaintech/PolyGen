import json, sqlite3
from app.core.config import DATABASE_PATH

def list_assets():
    with sqlite3.connect(DATABASE_PATH) as con:
        con.row_factory = sqlite3.Row
        con.execute("""CREATE TABLE IF NOT EXISTS assets (id TEXT PRIMARY KEY, name TEXT, filename TEXT, format TEXT, created_at TEXT, size_bytes INTEGER, storage TEXT, object_key TEXT)""")
        rows = con.execute("SELECT * FROM assets ORDER BY created_at DESC LIMIT 100").fetchall()
    return [dict(row) for row in rows]

def save_asset(asset: dict):
    with sqlite3.connect(DATABASE_PATH) as con:
        con.execute("""CREATE TABLE IF NOT EXISTS assets (id TEXT PRIMARY KEY, name TEXT, filename TEXT, format TEXT, created_at TEXT, size_bytes INTEGER, storage TEXT, object_key TEXT)""")
        from datetime import datetime, timezone
        con.execute("INSERT INTO assets VALUES (?,?,?,?,?,?,?,?)", (asset["id"], asset["name"], asset["filename"], asset["format"], datetime.now(timezone.utc).isoformat(), asset["size_bytes"], asset["storage"], asset.get("object_key")))
