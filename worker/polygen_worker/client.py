"""HTTP client for the PolyGen remote worker API."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import httpx


class PolyGenAPIError(RuntimeError):
    def __init__(self, status_code: int, detail: str):
        super().__init__(f"PolyGen API {status_code}: {detail}")
        self.status_code = status_code
        self.detail = detail


class PolyGenClient:
    def __init__(self, api_base: str, worker_token: str, worker_id: str, timeout_seconds: float = 120):
        if not api_base.startswith(("http://", "https://")):
            raise ValueError("POLYGEN_API_BASE_URL must be an http:// or https:// URL ending in /api")
        if not worker_token or len(worker_token) < 32:
            raise ValueError("POLYGEN_WORKER_TOKEN must contain at least 32 characters")
        if not worker_id or len(worker_id) > 120:
            raise ValueError("Worker ID must contain 1 to 120 characters")
        self.api = httpx.Client(
            base_url=api_base.rstrip("/") + "/",
            timeout=httpx.Timeout(timeout_seconds, connect=15),
            headers={
                "X-PolyGen-Worker-Token": worker_token,
                "Accept": "application/json",
            },
        )
        self.worker_id = worker_id

    def close(self):
        self.api.close()

    def _json(self, response: httpx.Response) -> Any:
        if not response.is_success:
            try:
                body = response.json()
                detail = body.get("detail", body)
            except Exception:
                detail = response.text[:1000]
            raise PolyGenAPIError(response.status_code, str(detail))
        return response.json() if response.content else None

    @staticmethod
    def _lease_headers(lease_token: str) -> dict[str, str]:
        return {"X-PolyGen-Lease-Token": lease_token}

    def recover_expired_runs(self):
        response = self.api.post("foundry/workers/runs/recover-expired")
        return self._json(response)

    def recover_expired_automation_runs(self):
        response = self.api.post("foundry/workers/automations/runs/recover-expired")
        return self._json(response)

    def tick_automation_schedules(self):
        response = self.api.post("foundry/workers/automations/schedules/tick")
        return self._json(response)

    def claim_next_automation_run(self, lease_seconds: int = 300):
        response = self.api.post(
            "foundry/workers/automations/runs/claim",
            json={"worker_id": self.worker_id, "lease_seconds": lease_seconds},
        )
        return self._json(response)

    def execute_automation_run(self, run_id: str, lease_token: str):
        response = self.api.post(
            f"foundry/workers/automations/runs/{run_id}/execute",
            json={"worker_id": self.worker_id, "lease_token": lease_token},
            timeout=300,
        )
        return self._json(response)

    def claim_next_run(self, lease_seconds: int = 120, capabilities=None):
        response = self.api.post(
            "foundry/workers/runs/claim",
            json={
                "worker_id": self.worker_id,
                "lease_seconds": lease_seconds,
                "capabilities": capabilities or [
                    {"framework": "scikit-learn", "task_type": "classification"},
                    {"framework": "scikit-learn", "task_type": "regression"},
                ],
            },
        )
        return self._json(response)

    def get_run_context(self, run_id: str, lease_token: str):
        response = self.api.get(
            f"foundry/workers/runs/{run_id}/context",
            params={"worker_id": self.worker_id},
            headers=self._lease_headers(lease_token),
        )
        return self._json(response)

    def download_dataset(self, run_id: str, lease_token: str, destination: str | Path):
        response = self.api.get(
            f"foundry/workers/runs/{run_id}/dataset",
            params={"worker_id": self.worker_id},
            headers=self._lease_headers(lease_token),
        )
        if not response.is_success:
            self._json(response)
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(response.content)
        digest = hashlib.sha256(response.content).hexdigest()
        expected = response.headers.get("X-PolyGen-Dataset-SHA256")
        if not expected or digest != expected:
            target.unlink(missing_ok=True)
            raise ValueError("Downloaded dataset failed SHA-256 verification")
        return {
            "path": target,
            "sha256": digest,
            "size_bytes": len(response.content),
            "format": response.headers.get("X-PolyGen-Dataset-Format", ""),
        }

    def heartbeat(self, run_id: str, lease_token: str, lease_seconds: int = 120):
        response = self.api.post(
            f"foundry/runs/{run_id}/heartbeat",
            json={
                "worker_id": self.worker_id,
                "lease_token": lease_token,
                "lease_seconds": lease_seconds,
            },
        )
        return self._json(response)

    def cancellation_requested(self, run_id: str, lease_token: str) -> bool:
        response = self.api.get(
            f"foundry/runs/{run_id}/cancellation",
            params={"worker_id": self.worker_id},
            headers=self._lease_headers(lease_token),
        )
        return bool(self._json(response)["cancel_requested"])

    def acknowledge_cancel(self, run_id: str, lease_token: str):
        response = self.api.post(
            f"foundry/runs/{run_id}/cancelled",
            json={"worker_id": self.worker_id, "lease_token": lease_token},
        )
        return self._json(response)

    def record_event(self, run_id: str, lease_token: str, level: str, message: str, metadata=None):
        response = self.api.post(
            f"foundry/runs/{run_id}/events",
            json={
                "worker_id": self.worker_id,
                "lease_token": lease_token,
                "level": level,
                "message": message,
                "metadata": metadata or {},
            },
        )
        return self._json(response)

    def record_metrics(self, run_id: str, lease_token: str, step: int, metrics: dict[str, float]):
        response = self.api.post(
            f"foundry/runs/{run_id}/metrics",
            json={
                "worker_id": self.worker_id,
                "lease_token": lease_token,
                "step": step,
                "metrics": metrics,
            },
        )
        return self._json(response)

    def create_artifact_upload(self, run_id: str, lease_token: str, artifact_path: str | Path):
        path = Path(artifact_path)
        digest = hashlib.sha256()
        size = 0
        with path.open("rb") as stream:
            while True:
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
                size += len(chunk)
        response = self.api.post(
            f"foundry/runs/{run_id}/artifacts",
            json={
                "worker_id": self.worker_id,
                "lease_token": lease_token,
                "filename": path.name,
                "content_type": "application/octet-stream",
                "sha256": digest.hexdigest(),
                "size_bytes": size,
            },
        )
        result = self._json(response)
        return result, digest.hexdigest(), size

    def upload_artifact_bytes(self, upload: dict, artifact_path: str | Path):
        with httpx.Client(timeout=httpx.Timeout(600, connect=30), follow_redirects=True) as uploader:
            with Path(artifact_path).open("rb") as stream:
                response = uploader.put(
                    upload["upload_url"],
                    headers=upload["upload_headers"],
                    content=stream,
                )
            if not response.is_success:
                raise PolyGenAPIError(response.status_code, response.text[:1000])

    def verify_artifact(self, run_id: str, lease_token: str, artifact_id: str):
        response = self.api.post(
            f"foundry/runs/{run_id}/artifacts/{artifact_id}/verify",
            json={"worker_id": self.worker_id, "lease_token": lease_token},
        )
        return self._json(response)

    def complete_run(self, run_id: str, lease_token: str, metrics: dict[str, float], artifact_id: str):
        response = self.api.post(
            f"foundry/runs/{run_id}/complete",
            json={
                "worker_id": self.worker_id,
                "lease_token": lease_token,
                "metrics": metrics,
                "artifact_id": artifact_id,
            },
        )
        return self._json(response)

    def fail_run(self, run_id: str, lease_token: str, error: str):
        response = self.api.post(
            f"foundry/runs/{run_id}/fail",
            json={
                "worker_id": self.worker_id,
                "lease_token": lease_token,
                "error": error[:2000],
            },
        )
        return self._json(response)

    def recover_expired_inference_requests(self):
        response = self.api.post("foundry/workers/inference/requests/recover-expired")
        return self._json(response)

    def claim_next_inference(self, capabilities, lease_seconds: int = 300):
        response = self.api.post(
            "foundry/workers/inference/requests/claim",
            json={
                "worker_id": self.worker_id,
                "lease_seconds": lease_seconds,
                "capabilities": capabilities,
            },
        )
        return self._json(response)

    def get_inference_context(self, request_id: str, lease_token: str):
        response = self.api.get(
            f"foundry/workers/inference/requests/{request_id}/context",
            params={"worker_id": self.worker_id},
            headers=self._lease_headers(lease_token),
        )
        return self._json(response)

    def download_model_artifact(self, artifact: dict, destination: str | Path):
        url = artifact.get("url")
        expected_hash = artifact.get("sha256")
        expected_size = artifact.get("size_bytes")
        if not isinstance(url, str) or not url.startswith("https://"):
            raise ValueError("Model artifact download URL must use HTTPS")
        if not isinstance(expected_hash, str) or len(expected_hash) != 64:
            raise ValueError("Model artifact SHA-256 metadata is invalid")
        if isinstance(expected_size, bool) or not isinstance(expected_size, int) or expected_size < 1:
            raise ValueError("Model artifact size metadata is invalid")
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        size = 0
        try:
            with httpx.Client(timeout=httpx.Timeout(600, connect=30), follow_redirects=True) as downloader:
                with downloader.stream("GET", url) as response:
                    if not response.is_success:
                        raise PolyGenAPIError(response.status_code, "Could not download model artifact")
                    with target.open("wb") as output:
                        for chunk in response.iter_bytes(chunk_size=1024 * 1024):
                            if not chunk:
                                continue
                            size += len(chunk)
                            if size > expected_size:
                                raise ValueError("Downloaded model artifact exceeded its registered size")
                            digest.update(chunk)
                            output.write(chunk)
            actual_hash = digest.hexdigest()
            if size != expected_size or actual_hash != expected_hash:
                raise ValueError("Downloaded model artifact failed registered SHA-256 or size verification")
            return {"path": target, "sha256": actual_hash, "size_bytes": size}
        except Exception:
            target.unlink(missing_ok=True)
            raise

    def heartbeat_inference(self, request_id: str, lease_token: str, lease_seconds: int = 300):
        response = self.api.post(
            f"foundry/workers/inference/requests/{request_id}/heartbeat",
            json={
                "worker_id": self.worker_id,
                "lease_token": lease_token,
                "lease_seconds": lease_seconds,
            },
        )
        return self._json(response)

    def complete_inference(self, request_id: str, lease_token: str, result: dict):
        response = self.api.post(
            f"foundry/workers/inference/requests/{request_id}/complete",
            json={
                "worker_id": self.worker_id,
                "lease_token": lease_token,
                "result": result,
            },
            timeout=300,
        )
        return self._json(response)

    def fail_inference(self, request_id: str, lease_token: str, error: str):
        response = self.api.post(
            f"foundry/workers/inference/requests/{request_id}/fail",
            json={
                "worker_id": self.worker_id,
                "lease_token": lease_token,
                "error": error[:2000],
            },
        )
        return self._json(response)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.close()


    def recover_expired_inference_requests(self):
        response = self.api.post("foundry/workers/inference/requests/recover-expired")
        return self._json(response)

    def claim_next_inference(self, capabilities, lease_seconds: int = 300):
        response = self.api.post(
            "foundry/workers/inference/requests/claim",
            json={
                "worker_id": self.worker_id,
                "lease_seconds": lease_seconds,
                "capabilities": capabilities,
            },
        )
        return self._json(response)

    def get_inference_context(self, request_id: str, lease_token: str):
        response = self.api.get(
            f"foundry/workers/inference/requests/{request_id}/context",
            params={"worker_id": self.worker_id},
            headers=self._lease_headers(lease_token),
        )
        return self._json(response)

    def download_model_artifact(self, artifact: dict, destination: str | Path):
        url = artifact.get("url")
        expected_hash = artifact.get("sha256")
        expected_size = artifact.get("size_bytes")
        if not isinstance(url, str) or not url.startswith("https://"):
            raise ValueError("Model artifact download URL must use HTTPS")
        if not isinstance(expected_hash, str) or len(expected_hash) != 64:
            raise ValueError("Model artifact SHA-256 metadata is invalid")
        if isinstance(expected_size, bool) or not isinstance(expected_size, int) or expected_size < 1:
            raise ValueError("Model artifact size metadata is invalid")
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        size = 0
        try:
            with httpx.Client(timeout=httpx.Timeout(600, connect=30), follow_redirects=True) as downloader:
                with downloader.stream("GET", url) as response:
                    if not response.is_success:
                        raise PolyGenAPIError(response.status_code, response.text[:1000])
                    with target.open("wb") as output:
                        for chunk in response.iter_bytes(chunk_size=1024 * 1024):
                            if not chunk:
                                continue
                            size += len(chunk)
                            if size > expected_size:
                                raise ValueError("Downloaded model artifact exceeded its registered size")
                            digest.update(chunk)
                            output.write(chunk)
            actual_hash = digest.hexdigest()
            if size != expected_size or actual_hash != expected_hash:
                raise ValueError("Downloaded model artifact failed registered SHA-256 or size verification")
            return {"path": target, "sha256": actual_hash, "size_bytes": size}
        except Exception:
            target.unlink(missing_ok=True)
            raise

    def heartbeat_inference(self, request_id: str, lease_token: str, lease_seconds: int = 300):
        response = self.api.post(
            f"foundry/workers/inference/requests/{request_id}/heartbeat",
            json={
                "worker_id": self.worker_id,
                "lease_token": lease_token,
                "lease_seconds": lease_seconds,
            },
        )
        return self._json(response)

    def complete_inference(self, request_id: str, lease_token: str, result: dict):
        response = self.api.post(
            f"foundry/workers/inference/requests/{request_id}/complete",
            json={
                "worker_id": self.worker_id,
                "lease_token": lease_token,
                "result": result,
            },
            timeout=300,
        )
        return self._json(response)

    def fail_inference(self, request_id: str, lease_token: str, error: str):
        response = self.api.post(
            f"foundry/workers/inference/requests/{request_id}/fail",
            json={
                "worker_id": self.worker_id,
                "lease_token": lease_token,
                "error": error[:2000],
            },
        )
        return self._json(response)
