"""Public website boundary. No public lead listing or model/asset access."""
import os
import re
import time
import uuid
from contextlib import contextmanager, closing
from typing import Literal

import httpx
import stripe
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator

from app.core.config import DATABASE_PATH
from app.core.sqlite import connect_database
from app.services.auth import consume_rate_limit

router = APIRouter(prefix="/site", tags=["Website"])


@contextmanager
def database():
    with closing(connect_database(DATABASE_PATH)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS site_leads(
            id TEXT PRIMARY KEY, created INTEGER, name TEXT, email TEXT, phone TEXT,
            message TEXT, consent INTEGER, delivery TEXT)""")
        db.execute("""CREATE TABLE IF NOT EXISTS site_metrics(
            day TEXT, event TEXT, total INTEGER, PRIMARY KEY(day,event))""")
        db.execute("""CREATE TABLE IF NOT EXISTS site_test_orders(
            id TEXT PRIMARY KEY, session TEXT UNIQUE, price TEXT, status TEXT)""")
        yield db


def limit(request: Request, attempts: int):
    ip = request.client.host if request.client else "unknown"
    try:
        consume_rate_limit(f"site:{request.url.path}:{ip}", attempts, 900)
    except PermissionError as exc:
        raise HTTPException(429, "Please try again later.") from exc


class Lead(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=2, max_length=80, pattern=r"^[^\x00-\x1f]+$")
    email: str = Field(max_length=254, pattern=r"^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+$")
    phone: str = Field(default="", pattern=r"^(\+?[1-9][0-9]{7,14})?$")
    message: str = Field(min_length=10, max_length=1600)
    website: str = Field(default="", max_length=0)
    consent: StrictBool

    @field_validator("consent")
    @classmethod
    def require_consent(cls, consent):
        if not consent:
            raise ValueError("Consent required")
        return consent


def notify(key, lead):
    status = "failed"
    try:
        response = httpx.post("https://api.resend.com/emails", timeout=8,
            headers={"Authorization": "Bearer " + os.environ["RESEND_API_KEY"],
                     "Idempotency-Key": key},
            json={"from": os.environ["SITE_FROM"], "to": [os.environ["SITE_INBOX"]],
                  "subject": "PolyGen demo request", "reply_to": lead.email,
                  "text": f"{lead.name}\n{lead.email}\n{lead.phone}\n\n{lead.message}"})
        if response.is_success:
            status = "accepted"
    except httpx.HTTPError:
        pass
    with database() as db:
        db.execute("UPDATE site_leads SET delivery=? WHERE id=?", (status, key))


@router.post("/leads", status_code=201)
def submit(lead: Lead, request: Request, tasks: BackgroundTasks):
    limit(request, 5)
    key = uuid.uuid4().hex
    mail = all(os.getenv(k) for k in ("RESEND_API_KEY", "SITE_FROM", "SITE_INBOX"))
    with database() as db:
        db.execute("INSERT INTO site_leads VALUES(?,?,?,?,?,?,?,?)",
                   (key, int(time.time()), lead.name, lead.email, lead.phone,
                    lead.message, 1, "pending" if mail else "local"))
    if mail:
        tasks.add_task(notify, key, lead)
    return {"saved": True}


class Metric(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event: Literal["visit", "demo", "request", "whatsapp", "studio"]
    consent: StrictBool


@router.post("/metrics", status_code=204)
def count(payload: Metric, request: Request):
    if not payload.consent:
        raise HTTPException(422, "Consent required")
    limit(request, 100)
    with database() as db:
        db.execute("""INSERT INTO site_metrics VALUES(date('now'),?,1)
                      ON CONFLICT(day,event) DO UPDATE SET total=total+1""", (payload.event,))


def sandbox():
    key = os.getenv("STRIPE_SECRET_KEY", "")
    secret = os.getenv("STRIPE_WEBHOOK_SECRET", "")
    origin = os.getenv("SITE_ORIGIN", "").rstrip("/")
    price = os.getenv("STRIPE_TEST_PRICE", "")
    if (key.startswith("sk_test_") and secret.startswith("whsec_")
            and re.fullmatch(r"price_[a-zA-Z0-9]+", price)
            and re.fullmatch(r"https://[a-zA-Z0-9.-]+(:[0-9]+)?", origin)):
        return key, secret, origin, price
    raise HTTPException(503, "Sandbox unavailable")


@router.get("/options")
def options():
    phone = os.getenv("SITE_WHATSAPP", "")
    try:
        sandbox()
        enabled = True
    except HTTPException:
        enabled = False
    return {"sandbox": enabled, "whatsapp": phone if re.fullmatch("[1-9][0-9]{7,14}", phone) else ""}


@router.post("/checkout")
def checkout(request: Request, settings=Depends(sandbox)):
    limit(request, 5)
    key, _, origin, price = settings
    order = uuid.uuid4().hex
    try:
        session = stripe.checkout.Session.create(
            api_key=key, mode="payment", client_reference_id=order,
            line_items=[{"price": price, "quantity": 1}],
            success_url=origin + "/?test=returned#pricing",
            cancel_url=origin + "/?test=cancelled#pricing")
    except stripe.StripeError as exc:
        raise HTTPException(502, "Sandbox unavailable") from exc
    if session.livemode or not session.url or not session.url.startswith("https://checkout.stripe.com/"):
        raise HTTPException(502, "Unexpected sandbox response")
    with database() as db:
        db.execute("INSERT INTO site_test_orders VALUES(?,?,?,?)",
                   (order, session.id, price, "pending"))
    return {"url": session.url}


@router.post("/stripe")
async def webhook(request: Request, settings=Depends(sandbox)):
    _, secret, _, _ = settings
    try:
        event = stripe.Webhook.construct_event(await request.body(),
                    request.headers.get("stripe-signature", ""), secret)
    except (ValueError, stripe.SignatureVerificationError, KeyError) as exc:
        raise HTTPException(400, "Invalid webhook") from exc
    if event.type in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
        session = event.data.object
        if event.livemode is False and session.payment_status == "paid":
            with database() as db:
                db.execute("""UPDATE site_test_orders SET status='test_paid'
                    WHERE id=? AND session=? AND status='pending'""",
                    (session.client_reference_id, session.id))
    return {"received": True}
