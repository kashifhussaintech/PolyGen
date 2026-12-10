"""Serve immutable, verified numeric decision trees without deserializing executable models."""
import hashlib
import json
import struct
from contextlib import closing

from app.core.config import DATABASE_PATH
from app.core.sqlite import connect_database
from app.services import foundry_artifacts as artifacts


def _connect():
    con = connect_database(DATABASE_PATH)
    con.execute("""CREATE TABLE IF NOT EXISTS foundry_deployments (
        version_id TEXT PRIMARY KEY, model_id TEXT NOT NULL,
        sha256 TEXT NOT NULL, model_json TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""")
    con.execute("""CREATE TABLE IF NOT EXISTS foundry_deployment_events (
        id INTEGER PRIMARY KEY, version_id TEXT NOT NULL, model_id TEXT NOT NULL,
        actor_id TEXT NOT NULL, action TEXT NOT NULL, sha256 TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""")
    con.execute("CREATE INDEX IF NOT EXISTS idx_deployment_events_version ON foundry_deployment_events(model_id,version_id,id)")
    return con


def _number(value):
    return type(value) in (int, float) and abs(value) <= 1.7976931348623157e308


def validate(tree):
    if not isinstance(tree, dict) or tree.get("format") != "polygen.tree.v1":
        raise ValueError("Unsupported serving format")
    names = tree.get("features")
    if not isinstance(names, list) or not 1 <= len(names) <= 100 or not all(
        isinstance(name, str) and name for name in names
    ) or len(set(names)) != len(names):
        raise ValueError("Invalid serving features")
    arrays = [tree.get(key) for key in ("left", "right", "feature", "threshold", "output")]
    if not all(isinstance(a, list) for a in arrays) or len({len(a) for a in arrays}) != 1 or not 1 <= len(arrays[0]) <= 2047:
        raise ValueError("Invalid tree dimensions")
    for i, (left, right, feature, threshold, output) in enumerate(zip(*arrays)):
        if type(left) != int or type(right) != int:
            raise ValueError("Invalid tree branch")
        if left == right == -1:
            if not (isinstance(output, (str, bool)) or _number(output)):
                raise ValueError("Invalid prediction output")
        elif not (i < left < len(arrays[0]) and i < right < len(arrays[0]) and type(feature) == int
                  and 0 <= feature < len(names) and _number(threshold)):
            raise ValueError("Invalid decision rule")


def deployed(model_id, version_id):
    with closing(_connect()) as con:
        row = con.execute("SELECT model_json FROM foundry_deployments WHERE model_id=? AND version_id=?",
                          (model_id, version_id)).fetchone()
    return json.loads(row[0]) if row else None


def deploy(model_id, version, actor_id):
    existing = deployed(model_id, version["id"])
    if existing:
        return existing["features"]
    artifact = artifacts.get_verified_artifact(version["source_run_id"], version["artifact_id"])
    if not artifact or artifact["filename"] != "served-tree.json" or artifact["verified_size_bytes"] > 1024 * 1024:
        raise ValueError("Promote a verified serving tree of at most 1 MiB")
    body = artifacts._r2_client().get_object(Bucket=artifacts.R2_BUCKET, Key=artifact["storage_key"])["Body"]
    with closing(body):
        data = body.read(1024 * 1024 + 1)
    digest = hashlib.sha256(data).hexdigest()
    if len(data) != artifact["verified_size_bytes"] or digest != artifact["verified_sha256"]:
        raise ValueError("Artifact failed deployment integrity verification")
    tree = json.loads(data)
    validate(tree)
    with closing(_connect()) as con, con:
        inserted = con.execute("INSERT OR IGNORE INTO foundry_deployments(version_id,model_id,sha256,model_json) VALUES(?,?,?,?)",
                    (version["id"], model_id, digest, data.decode("utf-8")))
        if inserted.rowcount:
            _record(con, model_id, version["id"], actor_id, "deployed", digest)
    return tree["features"]


def predict(tree, values):
    if set(values) != set(tree["features"]):
        raise ValueError("Provide exactly the features required by this version")
    ordered = []
    for name in tree["features"]:
        v = values[name]
        if not _number(v) or abs(v) > 3.4028234663852886e38:
            raise ValueError("Each feature must be a finite float32 number")
        ordered.append(struct.unpack("f", struct.pack("f", v))[0])
    i = 0
    while tree["left"][i] != -1:
        branch = "left" if ordered[tree["feature"][i]] <= tree["threshold"][i] else "right"
        i = tree[branch][i]
    return tree["output"][i]


def _record(con, model_id, version_id, actor_id, action, digest):
    con.execute("INSERT INTO foundry_deployment_events(model_id,version_id,actor_id,action,sha256) VALUES(?,?,?,?,?)",
                (model_id, version_id, actor_id, action, digest))


def withdraw(model_id, version_id, actor_id):
    with closing(_connect()) as con, con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT sha256 FROM foundry_deployments WHERE model_id=? AND version_id=?",
                          (model_id, version_id)).fetchone()
        if row:
            con.execute("DELETE FROM foundry_deployments WHERE model_id=? AND version_id=?", (model_id, version_id))
            _record(con, model_id, version_id, actor_id, "withdrawn", row["sha256"])


def history(model_id, version_id):
    with closing(_connect()) as con:
        return [dict(row) for row in con.execute(
            "SELECT action,actor_id,sha256,created_at FROM foundry_deployment_events "
            "WHERE model_id=? AND version_id=? ORDER BY id DESC LIMIT 20", (model_id, version_id))]
