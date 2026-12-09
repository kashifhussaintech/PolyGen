from polygen_worker import runner


class FakeClient:
    def __init__(self, *args, **kwargs):
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.calls.append("close")

    def recover_expired_runs(self):
        self.calls.append("recover_training")

    def recover_expired_automation_runs(self):
        self.calls.append("recover_automations")

    def tick_automation_schedules(self):
        self.calls.append("tick_schedules")

    def claim_next_automation_run(self, lease_seconds=300):
        self.calls.append(("claim_automation", lease_seconds))
        return {"id": "automation-run-1", "lease_token": "a" * 48}

    def execute_automation_run(self, run_id, lease_token):
        self.calls.append(("execute_automation", run_id, lease_token))
        return {"id": run_id, "status": "succeeded"}

    def claim_next_run(self, lease_seconds=120, capabilities=None):
        self.calls.append(("claim_training", capabilities))
        return None


def test_worker_ticks_schedules_and_executes_automation_before_training(monkeypatch):
    fake = FakeClient()
    monkeypatch.setattr(runner, "PolyGenClient", lambda *args, **kwargs: fake)

    runner.run_worker(
        "https://polygen.example/api",
        "w" * 48,
        worker_id="automation-test-worker",
        lease_seconds=120,
        poll_seconds=1,
        once=True,
    )

    assert "recover_training" in fake.calls
    assert "recover_automations" in fake.calls
    assert "tick_schedules" in fake.calls
    assert ("claim_automation", 300) in fake.calls
    assert ("execute_automation", "automation-run-1", "a" * 48) in fake.calls
    assert not any(isinstance(item, tuple) and item[0] == "claim_training" for item in fake.calls)
    assert fake.calls[-1] == "close"


def test_worker_once_exits_when_no_automation_or_training_is_queued(monkeypatch):
    class IdleClient(FakeClient):
        def claim_next_automation_run(self, lease_seconds=300):
            self.calls.append(("claim_automation", lease_seconds))
            return None

    fake = IdleClient()
    monkeypatch.setattr(runner, "PolyGenClient", lambda *args, **kwargs: fake)

    runner.run_worker(
        "https://polygen.example/api",
        "w" * 48,
        worker_id="idle-test-worker",
        poll_seconds=1,
        once=True,
    )

    training_claim = next(item for item in fake.calls if isinstance(item, tuple) and item[0] == "claim_training")
    assert training_claim[1] == [
        {"framework": "scikit-learn", "task_type": "classification"},
        {"framework": "scikit-learn", "task_type": "regression"},
    ]
    assert fake.calls[-1] == "close"
