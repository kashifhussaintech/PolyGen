import time

import pyotp
import pytest
from fastapi.testclient import TestClient

from app import owner
from app.api import routes, site
from app.main import app
from app.public_site import app as website, COOKIE
from app.services import auth

EMAIL = "admin@example.test"
PASSWORD = "test-owner-long-passphrase"


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    for module in [auth, site]:
        monkeypatch.setattr(module, "DATABASE_PATH", tmp_path / "empty.db")
    monkeypatch.setattr(auth, "AUTH_JWT_SECRET", "x" * 64)


@pytest.fixture
def enrolled(isolated, monkeypatch):
    seed = pyotp.random_base32()
    tick = int(time.time()) // 30 * 30
    monkeypatch.setattr(owner, "time", type("Clock", (), {"time":staticmethod(lambda: tick)}))
    owner.enroll(EMAIL, PASSWORD, seed, pyotp.TOTP(seed).at(tick))
    tick += 30
    return dict(email=EMAIL, password=PASSWORD, code=pyotp.TOTP(seed).at(tick))


def test_unconfigured_never_claimable(isolated):
    api = TestClient(app)
    for path in ["/api/auth/register", "/api/auth/refresh", "/docs", "/openapi.json"]:
        assert api.post(path,json={}).status_code in (404,405)
    for path in ["/api/jobs","/api/providers","/api/assets","/api/assets/a/download",
                 "/api/foundry/catalog","/api/foundry/projects","/api/foundry/models",
                 "/api/foundry/datasets","/api/foundry/runs","/api/auth/me"]:
        assert api.get(path).status_code == 401
    assert api.post("/api/jobs", json={"prompt":"a sample chair"}).status_code == 401
    assert api.post("/api/jobs/image",files={"image":("test.png", b"x")}).status_code == 401
    assert api.post("/api/auth/login",json=dict(email=EMAIL,password=PASSWORD,code="000000")).status_code == 401


def test_legacy_tokens_cannot_grant_administration(enrolled):
    api = TestClient(app)
    for email in (EMAIL, "outsider@example.test"):
        if email != EMAIL:
            auth.register_user(email,PASSWORD,"Member")
        old = auth.login_user(email,PASSWORD)
        assert api.get("/api/assets",headers={"Authorization":"Bearer "+old["access_token"]}).status_code == 401
    with pytest.raises(ValueError,match="already exists"):
        otp = pyotp.TOTP(pyotp.random_base32())
        owner.enroll("other@example.test", PASSWORD, otp.secret, otp.at(owner.time.time()))


def test_factor_replay_and_revocation(enrolled,monkeypatch):
    api = TestClient(app)
    path = "/api/auth/login"
    wrong = str((int(enrolled["code"])+1)%1000000).zfill(6)
    for change in [{"code":wrong},{"password":"incorrect"},{"email":"other@example.test"}]:
        assert api.post(path,json=enrolled|change).status_code == 401
    response = api.post(path,json=enrolled)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    token = response.json()["access_token"]
    assert api.post(path,json=enrolled).status_code == 401
    assert owner.resolve(token,"web") is None
    api.headers.update({"Authorization":"Bearer "+token})
    assert api.get("/api/auth/me").json()["email"] == EMAIL
    assert api.get("/api/providers").status_code == 200
    assert api.get("/api/foundry/catalog").status_code == 200

    class Body:
        closed = False
        def iter_chunks(self, chunk_size):
            yield b"GLB"
        def close(self):
            self.closed = True
    body = Body()
    monkeypatch.setattr(routes,"asset_location",lambda key: {"id":"a","storage":"cloudflare_r2","object_key":"assets/a"})
    monkeypatch.setattr(routes,"open_cloud_asset",lambda key: body)
    result = api.get("/api/assets/a/download")
    assert result.content == b"GLB" and body.closed and not result.history
    assert api.post("/api/auth/logout").status_code == 200
    assert api.get("/api/assets/a/download").status_code == 401


def test_throttling(enrolled):
    api = TestClient(app)
    for _ in range(8):
        assert api.post("/api/auth/login",json=enrolled|{"password":"bad"}).status_code == 401
    assert api.post("/api/auth/login",json=enrolled).status_code == 429


def test_website_is_private(enrolled):
    web = TestClient(website,base_url="https://testserver",follow_redirects=False)
    for path in ["/","/privacy.html","/site.js","/share.png","/sitemap.xml"]:
        assert web.get(path).headers["location"] == "/owner/login"
    for path in ["leads","metrics","checkout"]:
        assert web.post("/api/site/"+path,json={}).status_code == 401
    assert web.get("/api/site/options").status_code == 401
    result = web.post("/owner/login",data=enrolled)
    assert result.status_code == 303
    cookie = result.headers["set-cookie"].lower()
    assert all(k in cookie for k in ("httponly","secure","samesite=strict"))
    token = web.cookies.get(COOKIE)
    assert owner.resolve(token,"studio") is None
    assert web.get("/api/site/options").status_code == 200
    assert web.post("/owner/logout",headers={"sec-fetch-site":"cross-site"}).status_code == 403
    assert web.post("/owner/logout").status_code == 303
    assert not owner.resolve(token,"web")


def test_expired_session(enrolled):
    api = TestClient(app)
    token = api.post("/api/auth/login",json=enrolled).json()["access_token"]
    with auth._connection() as db:
        db.execute("UPDATE pg_owner_sessions SET expires=0")
    assert owner.resolve(token, "studio") is None


def test_invalid_login_fields_do_not_echo_password(isolated):
    result = TestClient(app).post("/api/auth/login", json={"password":PASSWORD,"code":"bad"})
    assert result.status_code == 422
    assert PASSWORD not in result.text
