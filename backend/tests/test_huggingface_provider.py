from pathlib import Path

import gradio_client

import app.providers.huggingface_space as provider_module
from app.providers.huggingface_space import HuggingFaceSpaceProvider


def test_text_generation_uses_existing_generate_endpoint(tmp_path, monkeypatch):
    generated = tmp_path / "generated.glb"
    generated.write_bytes(b"glb")
    calls = []

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def predict(self, *args, api_name=None):
            calls.append((args, api_name))
            return {"path": str(generated)}

    monkeypatch.setattr(gradio_client, "Client", FakeClient)
    monkeypatch.setattr(provider_module, "HF_SPACE_ID", "test/space")
    monkeypatch.setattr(provider_module, "HF_API_NAME", "/generate")

    result = HuggingFaceSpaceProvider().generate("A low-poly robot")

    assert result == str(generated)
    assert calls == [(("A low-poly robot",), "/generate")]


def test_image_generation_uses_separate_endpoint(tmp_path, monkeypatch):
    source = tmp_path / "reference.png"
    source.write_bytes(b"png")
    generated = tmp_path / "generated.glb"
    generated.write_bytes(b"glb")
    calls = []

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def predict(self, *args, api_name=None):
            calls.append((args, api_name))
            return str(generated)

    monkeypatch.setattr(gradio_client, "Client", FakeClient)
    monkeypatch.setattr(gradio_client, "handle_file", lambda path: f"upload:{Path(path).name}")
    monkeypatch.setattr(provider_module, "HF_SPACE_ID", "test/space")
    monkeypatch.setattr(provider_module, "HF_IMAGE_API_NAME", "/generate_from_image")

    result = HuggingFaceSpaceProvider().generate_from_image(str(source))

    assert result == str(generated)
    assert calls == [(("upload:reference.png",), "/generate_from_image")]


def test_gpu_limits_are_not_retried(monkeypatch):
    import pytest
    from app.services.orchestrator import _failure_message

    provider = HuggingFaceSpaceProvider()
    monkeypatch.setattr(provider_module.time, "sleep", lambda _: pytest.fail("unexpected retry"))
    for message in (
        "Requested GPU duration (270s) is larger than the maximum allowed. Capacity unavailable.",
        "ZeroGPU quota unavailable",
        "GPU duration exceeded (timeout)",
    ):
        calls = []

        def reject():
            calls.append(message)
            raise RuntimeError(message)

        with pytest.raises(RuntimeError) as error:
            provider._call_with_retry(reject)
        assert calls == [message]
        if "maximum allowed" in message:
            assert "reservation" in _failure_message(error.value, "Image")


def test_transient_capacity_still_retries(monkeypatch):
    delays = []
    monkeypatch.setattr(provider_module.time, "sleep", delays.append)

    def operation():
        if not delays:
            raise RuntimeError("Capacity unavailable")
        return "ready"

    assert HuggingFaceSpaceProvider()._call_with_retry(operation) == "ready"
    assert len(delays) == 1
