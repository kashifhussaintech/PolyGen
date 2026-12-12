"""Local operations only. No inbound network port or public admin route."""
import argparse
import json
import sqlite3
import sys
import tempfile
import urllib.request
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from sqlite_snapshot import snapshot

parser = argparse.ArgumentParser()
parser.add_argument("action", choices=["backup", "restore", "monitor", "report"])
parser.add_argument("source", help="Database path or public HTTPS origin for monitor")
parser.add_argument("target", nargs="?", help="New directory for backup or new file for restore")
args = parser.parse_args()
if args.action == "monitor":
    origin = args.source.rstrip("/")
    if not origin.startswith(("https://","http://127.0.0.1:")):
        parser.error("Use HTTPS for remote checks")
    for path in ["/", "/healthz", "/robots.txt"]:
        with urllib.request.urlopen(origin + path, timeout=10) as r:
            content = r.read()
            if r.status != 200 or not content:
                raise SystemExit("Failed " + path)
            if path == "/healthz" and json.loads(content)["status"] != "ok":
                raise SystemExit("Unhealthy")
            if path == "/" and (not r.url.endswith("/owner/login") or b'Owner sign-in' not in content):
                raise SystemExit("Owner gate not detected")
            if path == "/robots.txt" and b"Disallow: /" not in content:
                raise SystemExit("Unexpected robots policy")
            print(r.status, path)
    sys.exit()
src = Path(args.source).resolve(strict=True)
if args.action == "report":
    with closing(sqlite3.connect(src.as_uri()+"?mode=ro",uri=True)) as db:
        print("# PolyGen operator notes", datetime.now(timezone.utc).date())
        for table, query in [
            ("site_metrics","SELECT day,event,total FROM site_metrics ORDER BY day DESC LIMIT 100"),
            ("site_leads","SELECT delivery,count(*) FROM site_leads GROUP BY delivery"),
            ("site_test_orders","SELECT status,count(*) FROM site_test_orders GROUP BY status")]:
            print("\n##", table)
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
                for row in db.execute(query):
                    print("-", *row)
    sys.exit()
if not args.target:
    parser.error("Provide a target")
target = Path(args.target).resolve()
if args.action == "restore":
    snapshot(src, target)
else:
    target.mkdir(mode=0o700,parents=True,exist_ok=False)
    copy = target / "metadata.db"
    snapshot(src,copy)
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        restored = Path(tmp) / "check.db"
        snapshot(copy,restored)
        with closing(sqlite3.connect(restored)) as db:
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise SystemExit("Restore failed")
    print("Verified restore from", copy)
