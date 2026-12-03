import pytest


@pytest.fixture(autouse=True)
def block_hugging_face_network(monkeypatch):
    """Fail closed if a test accidentally attempts a real Hugging Face call."""
    try:
        import gradio_client
    except ImportError:
        return

    class NetworkBlockedClient:
        def __init__(self, *args, **kwargs):
            raise AssertionError("Tests must not create a real Hugging Face client")

    monkeypatch.setattr(gradio_client, "Client", NetworkBlockedClient)
