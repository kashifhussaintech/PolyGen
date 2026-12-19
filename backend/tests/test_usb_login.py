"""Exercise the JSON login as sent by the Android WebView."""
import time
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pyotp

from app import owner
from app.main import app
from app.services import auth


def test_android_owner_preflight_login_and_replay(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "DATABASE_PATH", tmp_path / "usb-login.db")
    now = int(time.time())
    monkeypatch.setattr(owner, "time", SimpleNamespace(time=lambda: now))
    seed = pyotp.random_base32()
    body = {"email": "fixture@example.test", "password": "fixture-only-password",
            "code": pyotp.TOTP(seed).at(now)}
    uid = owner.enroll(body["email"], body["password"], seed, body["code"])
    origin = "https://localhost"
    path = "/api/auth/login"
    client = TestClient(app, base_url="https://127.0.0.1:8843", headers={"Origin": origin})
    preflight = client.options(path, headers={"Access-Control-Request-Method": "POST",
                                              "Access-Control-Request-Headers": "content-type"})
    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == origin
    response = client.post(path, json=body)
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin
    headers = {"Authorization": "Bearer " + response.json()["access_token"]}
    assert client.get("/api/auth/me", headers=headers).json()["id"] == uid
    replay = client.post(path, json=body)
    assert replay.status_code == 401
    assert replay.headers["access-control-allow-origin"] == origin
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/auth/me", headers=headers).status_code == 401
