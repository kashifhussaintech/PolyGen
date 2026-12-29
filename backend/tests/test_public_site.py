import hashlib
import hmac
import json
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api import site
from app.public_site import app
from app.services import auth


@pytest.fixture
def client(tmp_path, monkeypatch, owner_headers):
    for k in ("RESEND_API_KEY","STRIPE_SECRET_KEY","SITE_WHATSAPP","STRIPE_TEST_PRICE","STRIPE_WEBHOOK_SECRET"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(site, "DATABASE_PATH", tmp_path / "site.db")
    monkeypatch.setattr(auth, "DATABASE_PATH", tmp_path / "site.db")
    from app.public_site import COOKIE
    from app import owner
    token = owner_headers()["Authorization"].split()[1]
    with auth._connection() as db:
        db.execute("UPDATE pg_owner_sessions SET audience='web'")
    client = TestClient(app, base_url="https://testserver")
    client.cookies.set(COOKIE,token)
    return client


lead = dict(name="Test User", message="Try a small dataset", email="test@example.org", consent=True)
prefix = "/api/site/"


def test_local(client):
    for change in [dict(website="spam"),dict(consent=False),dict(email="bad"),dict(message="  "),dict(phone="abc")]:
        assert client.post(prefix+"leads",json=lead|change).status_code == 422
    for _ in range(5):
        assert client.post(prefix+"leads",json=lead).status_code == 201
    assert client.post(prefix+"leads",json=lead).status_code == 429
    with site.database() as db:
        assert db.execute("SELECT COUNT(*) FROM site_leads WHERE delivery='local'").fetchone()[0] == 5
    assert client.post(prefix+"leads",content=b"x"*70000).status_code == 413


def test_metrics(client):
    for consent, expected in [(False,422),(True,204),(True,204)]:
        assert client.post(prefix+"metrics", json={"event":"visit","consent":consent}).status_code == expected
    assert client.post(prefix+"metrics",json={"event":"other","consent":True}).status_code == 422
    with site.database() as db:
        assert db.execute("SELECT total FROM site_metrics").fetchone()[0] == 2


@pytest.mark.parametrize("code,status", [(200,"accepted"), (503,"failed")])
def test_mail(client,monkeypatch,code,status):
    for k in ("RESEND_API_KEY","SITE_FROM","SITE_INBOX"):
        monkeypatch.setenv(k,"mock@example.org")
    def send(url,**kwargs):
        assert kwargs["json"]["to"] == ["mock@example.org"]
        return site.httpx.Response(code)
    monkeypatch.setattr(site.httpx,"post",send)
    assert client.post(prefix+"leads",json=lead).status_code == 201
    with site.database() as db:
        assert db.execute("SELECT delivery FROM site_leads").fetchone()[0] == status


def test_sandbox(client, monkeypatch):
    assert client.get(prefix+"options").json() == {"sandbox":False,"whatsapp":""}
    secret = "whsec_test"
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET",secret)
    monkeypatch.setenv("SITE_ORIGIN","https://example.org")
    monkeypatch.setenv("STRIPE_TEST_PRICE","price_demo")
    monkeypatch.setenv("STRIPE_SECRET_KEY","sk_live_example")
    assert client.post(prefix+"checkout").status_code == 503
    monkeypatch.setenv("STRIPE_SECRET_KEY","sk_test_example")
    def checkout(**kw):
        assert kw["line_items"] == [{"price":"price_demo","quantity":1}]
        return SimpleNamespace(id="cs_test",url="https://checkout.stripe.com/c/test",livemode=False)
    monkeypatch.setattr(site.stripe.checkout.Session,"create",checkout)
    assert client.post(prefix+"checkout",json={"price":0}).status_code == 200
    with site.database() as db:
        order = db.execute("SELECT id FROM site_test_orders").fetchone()[0]
    payload = json.dumps({"object":"event","type":"checkout.session.completed","livemode":False,
        "data":{"object":{"id":"cs_test","object":"checkout.session",
                           "payment_status":"paid","client_reference_id":order}}})
    assert client.post(prefix+"stripe",content=payload).status_code == 400
    stamp = int(time.time())
    signature = hmac.new(secret.encode(),f"{stamp}.{payload}".encode(),hashlib.sha256).hexdigest()
    for _ in range(2):
        assert client.post(prefix+"stripe",content=payload,
            headers={"Stripe-Signature":f"t={stamp},v1={signature}"}).status_code == 200
    with site.database() as db:
        assert db.execute("SELECT status FROM site_test_orders").fetchone()[0] == "test_paid"


def test_browser_origin_and_login_style(client, monkeypatch):
    import base64
    monkeypatch.setenv("SITE_ORIGIN", "https://testserver")
    page = client.get("/owner/login")
    assert page.headers["referrer-policy"] == "same-origin"
    assert client.get("/healthz").headers["referrer-policy"] == "no-referrer"
    style = page.text.split("<style>", 1)[1].split("</style>", 1)[0]
    digest = base64.b64encode(hashlib.sha256(style.encode()).digest()).decode()
    policy = page.headers["content-security-policy"]
    assert f"'sha256-{digest}'" in policy
    assert "'unsafe-inline'" not in policy
    for origin in ("null", "https://other.example", "http://testserver"):
        assert client.post("/owner/logout", headers={"Origin": origin}).status_code == 403
    assert client.post("/owner/logout", headers={"Origin": "https://testserver"},
                       follow_redirects=False).status_code == 303
