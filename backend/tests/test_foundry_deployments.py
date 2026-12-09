import pytest

from app.services import foundry, foundry_deployments


@pytest.fixture
def deployment_context(tmp_path, monkeypatch):
    database = tmp_path / "deployments.db"
    monkeypatch.setattr(foundry, "DATABASE_PATH", database)
    monkeypatch.setattr(foundry_deployments, "DATABASE_PATH", database)

    project = foundry.create_project("Serving tests")
    model = foundry.create_model(
        name="Serving classifier",
        task_type="classification",
        framework="scikit-learn",
        project_id=project["id"],
    )
    version = foundry.create_model_version(
        model["id"],
        "Verified artifact baseline",
        artifact_id="artifact-1",
        artifact_uri="r2://polygen-artifacts/project/run/model.joblib",
        source_run_id="run-1",
        metrics={"accuracy": 0.94},
    )
    artifact = {
        "id": "artifact-1",
        "uri": version["artifact_uri"],
        "status": "verified",
    }
    return project, model, version, artifact


def test_create_deployment_and_reactivate_same_version_idempotently(deployment_context):
    project, model, version, artifact = deployment_context
    first = foundry_deployments.create_deployment(
        project["id"], model, version, artifact, notes="First deployment"
    )
    assert first["status"] == "active"
    assert first["version_id"] == version["id"]
    assert first["artifact_id"] == artifact["id"]
    assert first["notes"] == "First deployment"

    foundry_deployments.disable_deployment(first["id"])
    second = foundry_deployments.create_deployment(
        project["id"], model, version, artifact, notes="Re-enabled deployment"
    )
    assert second["id"] == first["id"]
    assert second["status"] == "active"
    assert second["notes"] == "Re-enabled deployment"
    assert len(foundry_deployments.list_deployments(project["id"])) == 1


def test_new_version_replaces_previous_active_deployment(deployment_context):
    project, model, version, artifact = deployment_context
    first = foundry_deployments.create_deployment(project["id"], model, version, artifact)
    second_version = foundry.create_model_version(
        model["id"],
        "Second model snapshot",
        artifact_id="artifact-2",
        artifact_uri="r2://polygen-artifacts/project/run/model-v2.joblib",
        source_run_id="run-2",
        metrics={"accuracy": 0.96},
    )
    second_artifact = {
        "id": "artifact-2",
        "uri": second_version["artifact_uri"],
        "status": "verified",
    }
    second = foundry_deployments.create_deployment(
        project["id"], model, second_version, second_artifact
    )
    assert second["status"] == "active"
    assert foundry_deployments.get_deployment(first["id"])["status"] == "replaced"
    active = [item for item in foundry_deployments.list_deployments(project["id"]) if item["status"] == "active"]
    assert [item["id"] for item in active] == [second["id"]]


def test_enqueue_inference_is_idempotent_and_scoped_to_active_deployment(deployment_context):
    project, model, version, artifact = deployment_context
    deployment = foundry_deployments.create_deployment(project["id"], model, version, artifact)
    inputs = {"rows": [{"feature": 1.2}]}
    first = foundry_deployments.enqueue_inference(
        deployment["id"], project["id"], inputs, idempotency_key="prediction-123"
    )
    repeated = foundry_deployments.enqueue_inference(
        deployment["id"], project["id"], inputs, idempotency_key="prediction-123"
    )
    assert first["id"] == repeated["id"]
    assert first["status"] == "queued"
    assert first["inputs"] == inputs

    with pytest.raises(ValueError, match="different inference"):
        foundry_deployments.enqueue_inference(
            deployment["id"], project["id"], {"rows": [{"feature": 2.0}]},
            idempotency_key="prediction-123",
        )
    with pytest.raises(LookupError, match="Active model deployment"):
        foundry_deployments.enqueue_inference("missing-deployment", project["id"], inputs)


def test_inference_claim_requires_exact_framework_task_pair_and_completes(deployment_context):
    project, model, version, artifact = deployment_context
    deployment = foundry_deployments.create_deployment(project["id"], model, version, artifact)
    queued = foundry_deployments.enqueue_inference(
        deployment["id"], project["id"], {"rows": [{"feature": 2.5}]}
    )
    assert foundry_deployments.claim_next_inference(
        "wrong-worker",
        [{"framework": "transformers", "task_type": "text-generation"}],
    ) is None

    claim = foundry_deployments.claim_next_inference(
        "sklearn-worker",
        [{"framework": "scikit-learn", "task_type": "classification"}],
    )
    assert claim["id"] == queued["id"]
    assert claim["lease_token"]
    heartbeat = foundry_deployments.heartbeat_inference(
        claim["id"], "sklearn-worker", claim["lease_token"], lease_seconds=300
    )
    assert heartbeat["status"] == "running"
    completed = foundry_deployments.complete_inference(
        claim["id"], "sklearn-worker", claim["lease_token"],
        {"predictions": ["positive"], "probabilities": [{"positive": 0.91}]},
    )
    assert completed["status"] == "succeeded"
    assert completed["result"]["predictions"] == ["positive"]
    with pytest.raises(PermissionError):
        foundry_deployments.complete_inference(
            claim["id"], "sklearn-worker", claim["lease_token"], {"predictions": []}
        )


def test_expired_inference_lease_is_requeued_then_failed(deployment_context):
    project, model, version, artifact = deployment_context
    deployment = foundry_deployments.create_deployment(project["id"], model, version, artifact)
    request = foundry_deployments.enqueue_inference(
        deployment["id"], project["id"], {"rows": [{"feature": 3.0}]}
    )
    first = foundry_deployments.claim_next_inference(
        "worker-a", [{"framework": "scikit-learn", "task_type": "classification"}]
    )
    assert first["id"] == request["id"]
    with foundry_deployments._connection() as con:
        con.execute(
            "UPDATE foundry_inference_requests SET lease_expires_at=? WHERE id=?",
            ("2000-01-01T00:00:00+00:00", request["id"]),
        )
    assert foundry_deployments.recover_expired_inference() == {"requeued": 1, "failed": 0}
    second = foundry_deployments.claim_next_inference(
        "worker-b", [{"framework": "scikit-learn", "task_type": "classification"}]
    )
    assert second["attempt"] == 2
    with foundry_deployments._connection() as con:
        con.execute(
            "UPDATE foundry_inference_requests SET lease_expires_at=? WHERE id=?",
            ("2000-01-01T00:00:00+00:00", request["id"]),
        )
    assert foundry_deployments.recover_expired_inference(max_attempts=2) == {"requeued": 0, "failed": 1}
    assert foundry_deployments.get_inference_request(request["id"])["status"] == "failed"


def test_deployment_rejects_unverified_or_mismatched_artifact(deployment_context):
    project, model, version, artifact = deployment_context
    bad = {**artifact, "status": "pending"}
    with pytest.raises(ValueError, match="verified"):
        foundry_deployments.create_deployment(project["id"], model, version, bad)
    bad = {**artifact, "id": "different-artifact"}
    with pytest.raises(ValueError, match="does not match"):
        foundry_deployments.create_deployment(project["id"], model, version, bad)
