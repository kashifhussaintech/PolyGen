import json
from datetime import datetime, timedelta, timezone

import pytest

from app.services import (
    automation_planner,
    foundry,
    foundry_automations,
    foundry_datasets,
    foundry_runs,
)


@pytest.fixture
def automation_context(tmp_path, monkeypatch):
    database = tmp_path / "automations.db"
    monkeypatch.setattr(foundry, "DATABASE_PATH", database)
    monkeypatch.setattr(foundry_datasets, "DATABASE_PATH", database)
    monkeypatch.setattr(foundry_runs, "DATABASE_PATH", database)
    monkeypatch.setattr(foundry_automations, "DATABASE_PATH", database)

    project = foundry.create_project("Automation test project")
    model = foundry.create_model(
        name="Automation classifier",
        task_type="classification",
        framework="scikit-learn",
        project_id=project["id"],
    )
    dataset = {
        "id": "dataset-automation-1",
        "project_id": project["id"],
        "status": "ready",
        "format": "csv",
        "row_count": 50,
        "column_count": 3,
    }
    monkeypatch.setattr(foundry_datasets, "get_dataset", lambda dataset_id: dataset if dataset_id == dataset["id"] else None)
    return project, model, dataset


def test_manual_automation_validates_dataset_and_enqueues_experiment(automation_context):
    project, model, dataset = automation_context
    workflow = foundry_automations.create_workflow(
        project_id=project["id"],
        created_by="user-test",
        name="Train validated dataset",
        description="Validate then queue a training experiment.",
        trigger_type="manual",
        trigger_config={},
        steps=[
            {
                "id": "validate",
                "action": "dataset.assert_ready",
                "inputs": {"dataset_id": dataset["id"], "expected_format": "csv"},
            },
            {
                "id": "enqueue",
                "action": "experiment.enqueue",
                "inputs": {"model_id": model["id"], "dataset_id": dataset["id"], "parameters": {"n_estimators": 50}},
            },
        ],
    )
    queued = foundry_automations.queue_manual_run(workflow["id"], project["id"], "user-test")
    assert queued["status"] == "queued"

    claim = foundry_automations.claim_next_automation_run("automation-worker")
    assert claim["id"] == queued["id"]
    assert claim["lease_token"]

    completed = foundry_automations.execute_automation_run(
        claim["id"], "automation-worker", claim["lease_token"]
    )
    assert completed["status"] == "succeeded"
    assert [step["status"] for step in completed["steps"]] == ["succeeded", "succeeded"]
    experiment_id = completed["steps"][1]["output"]["experiment_run_id"]
    experiment = foundry_runs.get_run(experiment_id)
    assert experiment["status"] == "queued"
    assert experiment["project_id"] == project["id"]


def test_event_automation_is_idempotent(automation_context):
    project, _, dataset = automation_context
    workflow = foundry_automations.create_workflow(
        project["id"],
        "user-test",
        "When dataset is ready",
        trigger_type="event",
        trigger_config={"event_type": "dataset.ready"},
        steps=[{
            "id": "announce",
            "action": "notification.emit",
            "inputs": {"message": "Dataset is ready for review"},
        }],
    )
    first = foundry_automations.trigger_event(
        "dataset.ready", project["id"], {"dataset_id": dataset["id"]}, idempotency_key=dataset["id"]
    )
    second = foundry_automations.trigger_event(
        "dataset.ready", project["id"], {"dataset_id": dataset["id"]}, idempotency_key=dataset["id"]
    )
    assert len(first) == 1
    assert second[0]["id"] == first[0]["id"]
    assert first[0]["workflow_id"] == workflow["id"]

    claim = foundry_automations.claim_next_automation_run("automation-worker")
    done = foundry_automations.execute_automation_run(claim["id"], "automation-worker", claim["lease_token"])
    assert done["status"] == "succeeded"
    assert done["steps"][0]["output"]["recorded"] is True


def test_schedule_tick_queues_only_due_schedules(automation_context):
    project, _, _ = automation_context
    workflow = foundry_automations.create_workflow(
        project["id"],
        "user-test",
        "Scheduled housekeeping",
        trigger_type="schedule",
        trigger_config={"every_seconds": 300},
        steps=[{
            "id": "note",
            "action": "notification.emit",
            "inputs": {"message": "Scheduled PolyGen maintenance check"},
        }],
    )
    past = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
    with foundry_automations._connect() as con:
        con.execute(
            "UPDATE foundry_automation_workflows SET next_run_at=? WHERE id=?",
            (past, workflow["id"]),
        )
        con.commit()

    queued = foundry_automations.queue_due_schedules()
    assert len(queued) == 1
    assert queued[0]["trigger_type"] == "schedule"
    assert foundry_automations.queue_due_schedules() == []


def test_automation_definition_rejects_unapproved_actions_and_trigger_fields():
    with pytest.raises(ValueError, match="unsupported action"):
        foundry_automations.validate_definition(
            "Unsafe workflow",
            "",
            "manual",
            {},
            [{"id": "evil", "action": "shell.execute", "inputs": {"command": "whoami"}}],
        )

    with pytest.raises(ValueError, match="Unsupported event"):
        foundry_automations.validate_definition(
            "Invalid event",
            "",
            "event",
            {"event_type": "user.deleted"},
            [{"id": "note", "action": "notification.emit", "inputs": {"message": "x"}}],
        )


def test_expired_automation_lease_is_recovered(automation_context):
    project, _, _ = automation_context
    workflow = foundry_automations.create_workflow(
        project["id"],
        "user-test",
        "Recoverable workflow",
        steps=[{
            "id": "note",
            "action": "notification.emit",
            "inputs": {"message": "Recovery test"},
        }],
    )
    queued = foundry_automations.queue_manual_run(workflow["id"], project["id"], "user-test")
    claim = foundry_automations.claim_next_automation_run("automation-worker", lease_seconds=30)
    assert claim["id"] == queued["id"]

    with foundry_automations._connect() as con:
        con.execute(
            "UPDATE foundry_automation_runs SET lease_expires_at=? WHERE id=?",
            ("2000-01-01T00:00:00+00:00", claim["id"]),
        )
        con.commit()

    assert foundry_automations.recover_expired_automation_runs() == {"requeued": 1, "failed": 0}
    assert foundry_automations.get_workflow_run(claim["id"])["status"] == "queued"


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


def test_ai_automation_planner_returns_validated_proposal(monkeypatch):
    monkeypatch.setenv("POLYGEN_AUTOMATION_LLM_BASE_URL", "http://127.0.0.1:11434/v1")
    monkeypatch.setenv("POLYGEN_AUTOMATION_LLM_MODEL", "qwen2.5:1.5b")
    proposal = {
        "name": "Dataset ready notification",
        "description": "Notify the project when a dataset is ready.",
        "trigger_type": "event",
        "trigger_config": {"event_type": "dataset.ready"},
        "steps": [{
            "id": "notify",
            "action": "notification.emit",
            "inputs": {"message": "A dataset is ready for validation."},
        }],
    }
    monkeypatch.setattr(
        automation_planner.httpx,
        "post",
        lambda *args, **kwargs: FakeResponse({
            "choices": [{"message": {"content": json.dumps(proposal)}}]
        }),
    )

    result = automation_planner.propose_workflow("project-id", "Notify me when a dataset is ready")
    assert result == proposal


def test_ai_automation_planner_rejects_model_generated_code(monkeypatch):
    monkeypatch.setenv("POLYGEN_AUTOMATION_LLM_BASE_URL", "http://127.0.0.1:11434/v1")
    proposal = {
        "name": "Dangerous",
        "description": "Must be rejected.",
        "trigger_type": "manual",
        "trigger_config": {},
        "steps": [{
            "id": "run-shell",
            "action": "shell.execute",
            "inputs": {"command": "remove all files"},
        }],
    }
    monkeypatch.setattr(
        automation_planner.httpx,
        "post",
        lambda *args, **kwargs: FakeResponse({
            "choices": [{"message": {"content": json.dumps(proposal)}}]
        }),
    )
    with pytest.raises(ValueError, match="unsupported action"):
        automation_planner.propose_workflow("project-id", "Run a shell command")
