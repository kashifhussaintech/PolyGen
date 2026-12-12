import pytest
from app.services.foundry_serving import predict, validate


def test_tree_matches_training_threshold_and_rejects_bad_inputs():
    tree = dict(format="polygen.tree.v1", features=["x"], left=[1,-1,-1], right=[2,-1,-1],
                feature=[0,-2,-2], threshold=[1.0,-2,-2], output=["low","low","high"])
    validate(tree)
    assert predict(tree, {"x": 1.00000001}) == "low"
    assert predict(tree, {"x": 1.01}) == "high"
    for values in ({}, {"x": True}, {"x": float("inf")}, {"x": 0, "extra": 0}):
        with pytest.raises(ValueError):
            predict(tree, values)
    tree["right"][0] = 0
    with pytest.raises(ValueError):
        validate(tree)


def test_deployment_integrity_and_audited_withdrawal(tmp_path, monkeypatch):
    import hashlib
    import io
    import json
    from app.services import foundry_serving as serving

    payload = json.dumps(dict(format="polygen.tree.v1", features=["x"], left=[-1],
                              right=[-1], feature=[-2], threshold=[-2], output=["red"])).encode()
    digest = hashlib.sha256(payload).hexdigest()
    artifact = {"filename": "served-tree.json", "storage_provider": "cloudflare_r2", "storage_key": "key", "verified_sha256": digest,
                "verified_size_bytes": len(payload)}
    monkeypatch.setattr(serving, "DATABASE_PATH", tmp_path / "model.db")
    monkeypatch.setattr(serving.artifacts, "get_verified_artifact", lambda *_: artifact)

    class Store:
        def get_object(self, **kwargs):
            return {"Body": io.BytesIO(payload)}

    monkeypatch.setattr(serving.artifacts, "_r2_client", Store)
    version = {"id": "version", "artifact_id": "artifact", "source_run_id": "run"}
    for _ in range(2):
        assert serving.deploy("model", version, "admin") == ["x"]
    assert serving.predict(serving.deployed("model", "version"), {"x": 1}) == "red"
    assert serving.deployed("other-model", "version") is None
    serving.withdraw("model", "version", "admin")
    assert serving.deployed("model", "version") is None
    assert [e["action"] for e in serving.history("model", "version")] == ["withdrawn", "deployed"]
    artifact["verified_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="integrity"):
        serving.deploy("model", version, "admin")
