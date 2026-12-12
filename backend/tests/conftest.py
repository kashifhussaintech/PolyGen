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


@pytest.fixture
def owner_headers(tmp_path, monkeypatch):
    from app.services import auth
    from app import owner
    import pyotp
    from types import SimpleNamespace

    monkeypatch.setattr(auth, "DATABASE_PATH", tmp_path/"test-owner.db")
    def issue(email="user@example.test", password="testing-a-strong-password"):
        seed = pyotp.random_base32()
        owner.enroll(email, password, seed, pyotp.TOTP(seed).now())
        with auth._connection() as db:
            db.execute("UPDATE pg_owner SET last_step=-1")
        login = owner.Credentials(email=email, password=password, code=pyotp.TOTP(seed).now())
        token, _ = owner.login(login, SimpleNamespace(client=None), "studio")
        return {"Authorization": "Bearer " + token}
    return issue
