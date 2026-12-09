"""Long-running PolyGen tabular worker with lease renewal and safe shutdown."""
from __future__ import annotations

import logging
import os
from importlib.util import find_spec
import socket
import tempfile
import threading
import time
from pathlib import Path

from .client import PolyGenAPIError, PolyGenClient
from .trainer import train_tabular

LOGGER = logging.getLogger("polygen.worker")


def get_supported_capabilities():
    capabilities = [
        {"framework": "scikit-learn", "task_type": "classification"},
        {"framework": "scikit-learn", "task_type": "regression"},
    ]
    if find_spec("torch") is None or find_spec("transformers") is None:
        return capabilities

    capabilities.append({
        "framework": "transformers",
        "task_type": "text-classification",
    })
    optional_modules = ("peft", "bitsandbytes", "accelerate")
    if not all(find_spec(name) is not None for name in optional_modules):
        return capabilities

    try:
        import torch
        if torch.cuda.is_available():
            capabilities.append({
                "framework": "transformers",
                "task_type": "text-generation",
            })
    except Exception as exc:
        LOGGER.warning("QLoRA capability disabled: CUDA runtime check failed (%s)", type(exc).__name__)
    return capabilities


class LeaseKeeper:
    def __init__(self, client: PolyGenClient, run_id: str, lease_token: str, lease_seconds: int):
        self.client = client
        self.run_id = run_id
        self.lease_token = lease_token
        self.lease_seconds = lease_seconds
        self.interval = max(5, lease_seconds // 3)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name=f"polygen-lease-{run_id[:8]}", daemon=True)
        self.cancel_requested = threading.Event()
        self.lost = threading.Event()
        self.last_error: str | None = None

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread.join(timeout=5)

    def _loop(self):
        failures = 0
        while not self._stop.wait(self.interval):
            try:
                self.client.heartbeat(self.run_id, self.lease_token, self.lease_seconds)
                if self.client.cancellation_requested(self.run_id, self.lease_token):
                    self.cancel_requested.set()
                failures = 0
            except PolyGenAPIError as exc:
                failures += 1
                self.last_error = str(exc)
                if exc.status_code in {401, 403, 404, 409} or failures >= 3:
                    self.lost.set()
                    return
                LOGGER.warning("Temporary worker heartbeat failure (%s/3): %s", failures, exc)
            except Exception as exc:
                failures += 1
                self.last_error = f"{type(exc).__name__}: {exc}"
                if failures >= 3:
                    self.lost.set()
                    return
                LOGGER.warning("Temporary worker heartbeat network failure (%s/3): %s", failures, exc)


def process_run(client: PolyGenClient, run: dict, lease_seconds: int = 120):
    run_id = run["id"]
    lease_token = run.get("lease_token")
    if not isinstance(lease_token, str) or len(lease_token) < 32:
        raise RuntimeError("Claim response did not include a valid worker lease token")

    keeper = LeaseKeeper(client, run_id, lease_token, lease_seconds)
    keeper.start()
    try:
        client.record_event(run_id, lease_token, "info", "Worker claimed experiment run", {
            "worker_id": client.worker_id,
        })
        context = client.get_run_context(run_id, lease_token)
        framework = str((context.get("model") or {}).get("framework") or "").lower()
        task_type = str((context.get("model") or {}).get("task_type") or "").lower()
        adapter_name = (
            "polygen.transformers.qlora.text-generation.v1"
            if framework == "transformers" and task_type == "text-generation"
            else "polygen.transformers.text-classification.v1"
            if framework == "transformers" and task_type == "text-classification"
            else "polygen.sklearn.tabular.v1"
        )
        client.record_event(run_id, lease_token, "info", "Training adapter selected", {
            "framework": framework,
            "task_type": task_type,
            "adapter": adapter_name,
        })
        with tempfile.TemporaryDirectory(prefix="polygen-worker-") as temp_dir:
            root = Path(temp_dir)
            filename = Path(context["dataset"]["original_filename"]).name
            dataset_path = root / filename
            downloaded = client.download_dataset(run_id, lease_token, dataset_path)
            if downloaded["sha256"] != context["dataset"]["sha256"]:
                raise RuntimeError("Dataset content hash did not match registered metadata")

            if keeper.lost.is_set():
                raise RuntimeError("Worker lease was lost before training began")
            if keeper.cancel_requested.is_set():
                client.acknowledge_cancel(run_id, lease_token)
                LOGGER.info("Run %s cancelled before training", run_id)
                return

            client.record_event(run_id, lease_token, "info", "Dataset downloaded and SHA-256 verified", {
                "dataset_id": context["dataset"]["id"],
                "size_bytes": downloaded["size_bytes"],
            })
            if framework == "transformers" and task_type == "text-generation":
                from .trainer_llm import train_llm_lora
                artifact_path = root / "qlora-adapter.zip"
                metrics, artifact_path = train_llm_lora(context, dataset_path, artifact_path)
            elif framework == "transformers" and task_type == "text-classification":
                from .trainer_transformers import train_text_classifier
                artifact_path = root / "model-bundle.zip"
                metrics, artifact_path = train_text_classifier(context, dataset_path, artifact_path)
            else:
                artifact_path = root / "model.joblib"
                metrics, artifact_path = train_tabular(context, dataset_path, artifact_path)
            if keeper.lost.is_set():
                raise RuntimeError("Worker lease was lost during model training")
            if keeper.cancel_requested.is_set() or client.cancellation_requested(run_id, lease_token):
                client.acknowledge_cancel(run_id, lease_token)
                LOGGER.info("Run %s cancelled after training", run_id)
                return

            client.record_metrics(run_id, lease_token, 1, metrics)
            client.record_event(run_id, lease_token, "info", "Training and validation completed", metrics)
            upload, digest, size = client.create_artifact_upload(run_id, lease_token, artifact_path)
            client.record_event(run_id, lease_token, "info", "Uploading trained model artifact", {
                "artifact_id": upload["artifact"]["id"],
                "sha256": digest,
                "size_bytes": size,
            })
            client.upload_artifact_bytes(upload, artifact_path)
            verification = client.verify_artifact(run_id, lease_token, upload["artifact"]["id"])
            if not verification.get("verified"):
                raise RuntimeError("Artifact verification did not complete successfully")
            if keeper.lost.is_set():
                raise RuntimeError("Worker lease was lost before experiment completion")
            if keeper.cancel_requested.is_set() or client.cancellation_requested(run_id, lease_token):
                client.acknowledge_cancel(run_id, lease_token)
                LOGGER.info("Run %s cancelled after artifact upload; verified artifact remains unpromoted", run_id)
                return

            completed = client.complete_run(run_id, lease_token, metrics, upload["artifact"]["id"])
            LOGGER.info(
                "Run %s completed with status=%s artifact=%s",
                run_id, completed.get("status"), upload["artifact"]["id"],
            )
    except Exception as exc:
        if not keeper.lost.is_set():
            try:
                client.record_event(run_id, lease_token, "error", "Worker execution failed", {
                    "error_type": type(exc).__name__,
                    "error": str(exc)[:1000],
                })
            except Exception:
                LOGGER.exception("Could not append failure event for run %s", run_id)
            try:
                client.fail_run(run_id, lease_token, f"{type(exc).__name__}: {exc}")
            except Exception:
                LOGGER.exception("Could not mark run %s failed; the lease may have expired", run_id)
        raise
    finally:
        keeper.stop()


class InferenceLeaseKeeper:
    def __init__(self, client: PolyGenClient, request_id: str, lease_token: str, lease_seconds: int):
        self.client = client
        self.request_id = request_id
        self.lease_token = lease_token
        self.lease_seconds = lease_seconds
        self.interval = max(5, lease_seconds // 3)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name=f"polygen-inference-lease-{request_id[:8]}", daemon=True)
        self.lost = threading.Event()
        self.last_error: str | None = None

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread.join(timeout=5)

    def _loop(self):
        failures = 0
        while not self._stop.wait(self.interval):
            try:
                self.client.heartbeat_inference(self.request_id, self.lease_token, self.lease_seconds)
                failures = 0
            except PolyGenAPIError as exc:
                failures += 1
                self.last_error = str(exc)
                if exc.status_code in {401, 403, 404, 409} or failures >= 3:
                    self.lost.set()
                    return
                LOGGER.warning("Temporary inference lease heartbeat failure (%s/3): %s", failures, exc)
            except Exception as exc:
                failures += 1
                self.last_error = f"{type(exc).__name__}: {exc}"
                if failures >= 3:
                    self.lost.set()
                    return
                LOGGER.warning("Temporary inference heartbeat network failure (%s/3): %s", failures, exc)


def process_inference(client: PolyGenClient, request: dict, lease_seconds: int = 300):
    request_id = request["id"]
    lease_token = request.get("lease_token")
    if not isinstance(lease_token, str) or len(lease_token) < 32:
        raise RuntimeError("Inference claim did not include a valid lease token")
    keeper = InferenceLeaseKeeper(client, request_id, lease_token, lease_seconds)
    keeper.start()
    try:
        client.record_inference_event = getattr(client, "record_inference_event", None)
        context = client.get_inference_context(request_id, lease_token)
        with tempfile.TemporaryDirectory(prefix="polygen-inference-") as temp_dir:
            root = Path(temp_dir)
            artifact_path = root / Path(context["artifact"]["filename"]).name
            downloaded = client.download_model_artifact(context["artifact"], artifact_path)
            if downloaded["sha256"] != context["artifact"]["sha256"]:
                raise RuntimeError("Model artifact SHA-256 does not match deployment metadata")
            if keeper.lost.is_set():
                raise RuntimeError("Inference request lease was lost before prediction began")
            from .inference import run_inference
            inference_context = {
                "request": context["request"],
                "deployment": context["deployment"],
                "model": context["model"],
                "version": context["version"],
            }
            result = run_inference(inference_context, artifact_path, root / "loaded")
            if keeper.lost.is_set():
                raise RuntimeError("Inference request lease was lost before result submission")
            completed = client.complete_inference(request_id, lease_token, result)
            LOGGER.info("Inference request %s completed with status=%s", request_id, completed.get("status"))
    except Exception as exc:
        if not keeper.lost.is_set():
            try:
                client.fail_inference(request_id, lease_token, f"{type(exc).__name__}: {exc}")
            except Exception:
                LOGGER.exception("Could not mark inference request %s failed; its lease may have expired", request_id)
        raise
    finally:
        keeper.stop()


def run_worker(
    api_base: str,
    worker_token: str,
    worker_id: str | None = None,
    lease_seconds: int = 120,
    poll_seconds: float = 5,
    once: bool = False,
):
    worker_id = worker_id or f"{socket.gethostname()}-{os.getpid()}"
    last_schedule_tick = None
    supported_capabilities = get_supported_capabilities()
    with PolyGenClient(api_base, worker_token, worker_id) as client:
        LOGGER.info(
            "PolyGen worker %s started (capabilities=%s + allowlisted automations)",
            worker_id, supported_capabilities,
        )
        while True:
            try:
                client.recover_expired_runs()
                client.recover_expired_automation_runs()
                client.recover_expired_inference_requests()

                now = time.monotonic()
                if last_schedule_tick is None or now - last_schedule_tick >= 60:
                    client.tick_automation_schedules()
                    last_schedule_tick = now

                automation_run = client.claim_next_automation_run(lease_seconds=300)
                if automation_run is not None:
                    try:
                        lease_token = automation_run.get("lease_token")
                        if not isinstance(lease_token, str) or len(lease_token) < 32:
                            raise RuntimeError("Automation claim did not include a valid lease token")
                        result = client.execute_automation_run(automation_run["id"], lease_token)
                        LOGGER.info(
                            "Automation %s completed with status=%s",
                            automation_run["id"], result.get("status"),
                        )
                    except Exception:
                        LOGGER.exception("Automation run %s failed", automation_run.get("id"))
                    if once:
                        return
                    continue

                inference_request = client.claim_next_inference(
                    supported_capabilities, lease_seconds=300
                )
                if inference_request is not None:
                    try:
                        process_inference(client, inference_request, lease_seconds=300)
                    except Exception:
                        LOGGER.exception("Inference request %s failed", inference_request.get("id"))
                    if once:
                        return
                    continue

                run = client.claim_next_run(
                    lease_seconds=lease_seconds,
                    capabilities=supported_capabilities,
                )
                if run is None:
                    if once:
                        return
                    time.sleep(max(1, poll_seconds))
                    continue

                try:
                    process_run(client, run, lease_seconds=lease_seconds)
                except Exception:
                    LOGGER.exception("Training run %s failed", run.get("id"))
                if once:
                    return
            except KeyboardInterrupt:
                LOGGER.info("Worker shutdown requested")
                return
            except PolyGenAPIError:
                LOGGER.exception("Could not poll PolyGen API")
                if once:
                    raise
                time.sleep(max(5, poll_seconds))
