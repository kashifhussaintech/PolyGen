import gradio_client

import app.providers.huggingface_space as provider_module
from app.providers.huggingface_space import HuggingFaceSpaceProvider


def test_gradio_client_receives_configured_http_timeout(monkeypatch):
    captured = {}

    class FakeClient:
        def __init__(self, *args, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(gradio_client, "Client", FakeClient)
    monkeypatch.setattr(provider_module, "HF_SPACE_ID", "test/space")
    monkeypatch.setattr(provider_module, "HF_TOKEN", "")
    monkeypatch.setattr(provider_module, "HF_CLIENT_TIMEOUT_SECONDS", 300)

    HuggingFaceSpaceProvider()._create_client()

    assert captured["httpx_kwargs"]["timeout"] == 300
