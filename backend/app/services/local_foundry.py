"""Single-machine tabular fallback using the same trainer as the CPU worker."""
from functools import lru_cache
from hashlib import sha256
import logging
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
from threading import Lock

from app.core.config import BASE_DIR, FOUNDRY_LOCAL
from app.services import foundry, foundry_artifacts as artifacts, foundry_automations
from app.services import foundry_datasets as datasets, foundry_runs as runs

TRAINER = BASE_DIR.parent / "worker" / "polygen_worker" / "trainer.py"
WORKER = "local-tabular"
_slot = Lock()


@lru_cache(maxsize=1)
def _trainer():
    return runpy.run_path(str(TRAINER))["train_tabular"]


def schedule(run, tasks):
    if not FOUNDRY_LOCAL:
        return run
    model = foundry.get_model(run["model_id"])
    if not model or model["framework"] not in ("scikit-learn", "sklearn") or model["task_type"] not in ("classification", "regression"):
        return run
    # Compose ships the trainer in the companion tabular-worker container.
    if TRAINER.is_file():
        tasks.add_task(_execute, run["id"])
    return {**run, "local": True}


def _execute(run_id):
    with _slot:
        run = runs.claim_next_run(WORKER, lease_seconds=600, run_id=run_id)
        if not run:
            return  # Cancelled or already claimed by a connected worker.
        lease = run.pop("lease_token")
        try:
            path, dataset = datasets.get_dataset_file(run["dataset_id"])
            if sha256(path.read_bytes()).hexdigest() != dataset["sha256"]:
                raise ValueError("Dataset integrity check failed")
            context = {"run": run, "model": foundry.get_model(run["model_id"]), "dataset": dataset}
            with TemporaryDirectory() as folder:
                metrics, output = _trainer()(context, path, Path(folder) / "model.joblib")
                if runs.is_cancel_requested(run_id, WORKER, lease):
                    return runs.acknowledge_cancel(run_id, WORKER, lease)
                data = output.read_bytes()
                scope = (run["project_id"], run_id, WORKER)
                content_type = "application/json" if output.suffix == ".json" else "application/octet-stream"
                upload = artifacts.create_upload(*scope, output.name, content_type, sha256(data).hexdigest(), len(data))
                artifact_id = upload["artifact"]["id"]
                record = (run["project_id"], run_id, artifact_id, WORKER)
                artifacts.store_local_upload(*record, data)
                verified = artifacts.verify_upload(*record)
                runs.complete_run(run_id, WORKER, metrics, verified["uri"], lease_token=lease)
        except Exception as exc:
            if runs.is_cancel_requested(run_id, WORKER, lease):
                return runs.acknowledge_cancel(run_id, WORKER, lease)
            reason = str(exc) if isinstance(exc, ValueError) else "Local training failed. Check worker dependencies and dataset."
            return runs.fail_run(run_id, WORKER, reason, lease_token=lease)
        try:
            foundry_automations.trigger_event(
                "experiment.succeeded", run["project_id"],
                {"run_id": run_id, "model_id": run["model_id"], "metrics": metrics},
                idempotency_key=run_id,
            )
        except Exception:
            logging.getLogger(__name__).exception("Could not queue experiment completion event")
