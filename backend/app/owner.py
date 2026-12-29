"""Local owner enrollment and server-side sessions. No HTTP enrollment or recovery."""
import getpass
import hashlib
import os
import secrets
import sys
import time
import uuid

import pyotp
from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from app.services import auth

TTL = 3600


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=5, max_length=254)
    password: SecretStr = Field(min_length=1, max_length=256)
    code: str = Field(default="", pattern=r"^([0-9]{6})?$")


def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS pg_owner (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),
        user_id TEXT UNIQUE NOT NULL, seed TEXT NOT NULL, last_step INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS pg_owner_sessions (
        audience TEXT PRIMARY KEY, user_id TEXT NOT NULL, digest TEXT NOT NULL,
        expires INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS pg_demo_users (
        user_id TEXT PRIMARY KEY)""")
    db.execute("""CREATE TABLE IF NOT EXISTS pg_demo_sessions (
        digest TEXT PRIMARY KEY, user_id TEXT NOT NULL, audience TEXT NOT NULL,
        expires INTEGER NOT NULL)""")


def enroll(email, password, seed, code):
    email = email.strip().lower()
    if not auth.EMAIL_RE.fullmatch(email) or len(email) > 254:
        raise ValueError("Enter a valid email address.")
    step = int(time.time()) // 30
    if not pyotp.TOTP(seed).verify(code, for_time=step * 30):
        raise ValueError("Authenticator check failed. No change made.")
    with auth._connection() as db:
        schema(db)
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM pg_owner").fetchone():
            raise ValueError("An owner already exists. Enrollment locked.")
        existing = db.execute("SELECT * FROM auth_users WHERE email=?", (email,)).fetchone()
        if existing:
            if existing["status"] != "active" or not auth._verify_password(password, existing["password_hash"]):
                raise ValueError("Existing account verification failed.")
            uid = existing["id"]
        else:
            if not 16 <= len(password) <= 256:
                raise ValueError("New passwords must contain 16 to 256 characters.")
            uid = str(uuid.uuid4())
            db.execute("""INSERT INTO auth_users(id,email,display_name,password_hash,status,created_at,updated_at)
                        VALUES(?,?,?,?,'active',datetime('now'),datetime('now'))""",
                       (uid, email, "Owner", auth._password_hash(password)))
        db.execute("INSERT INTO pg_owner VALUES(1,?,?,?)", (uid, seed, step - 1))
        db.execute("DELETE FROM pg_owner_sessions")
        db.execute("UPDATE auth_refresh_sessions SET revoked_at=? WHERE revoked_at IS NULL", (int(time.time()),))
    return uid


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def login(credentials: Credentials, request: Request, audience: str):
    peer = request.client.host if request.client else "unknown"
    try:
        auth.consume_rate_limit("owner-login:" + peer, 8, 900)
    except PermissionError:
        raise HTTPException(429, "Try again later.", headers={"Retry-After": "900"})
    denied = HTTPException(401, "Sign-in failed. Check your credentials and use a fresh code.")
    with auth._connection() as db:
        schema(db)
        if audience == "studio" and not credentials.code and os.getenv("POLYGEN_DEMO_AUTH", "").strip().lower() == "true":
            demo_row = db.execute(
                """SELECT u.* FROM pg_demo_users d JOIN auth_users u
                   ON d.user_id=u.id WHERE NOT EXISTS (SELECT 1 FROM pg_owner WHERE user_id=u.id) AND lower(u.email)=? AND u.status='active'""",
                (credentials.email.strip().lower(),),
            ).fetchone()
            if not demo_row or not auth._verify_password(
                credentials.password.get_secret_value(), demo_row["password_hash"]
            ):
                raise denied
            token = secrets.token_urlsafe(48)
            db.execute(
                "INSERT OR REPLACE INTO pg_demo_sessions VALUES(?,?,?,?)",
                (digest(token), demo_row["id"], audience, int(time.time()) + TTL),
            )
            return token, auth._safe_user(demo_row)
        if not credentials.code:
            raise denied
        row = db.execute("""SELECT u.*,o.seed FROM pg_owner o JOIN auth_users u
                            ON o.user_id=u.id WHERE u.status='active'""").fetchone()
        if not row or not auth._verify_password(credentials.password.get_secret_value(), row["password_hash"]):
            raise denied
        step = int(time.time()) // 30
        if (row["email"].lower() != credentials.email.strip().lower()
                or not pyotp.TOTP(row["seed"]).verify(credentials.code, for_time=step * 30)):
            raise denied
        # A code can only be consumed once, even for simultaneous requests.
        if db.execute("""UPDATE pg_owner SET last_step=? WHERE user_id=? AND seed=?
                         AND last_step<?""", (step,row["id"],row["seed"],step)).rowcount != 1:
            raise denied
        token = secrets.token_urlsafe(48)
        db.execute("INSERT OR REPLACE INTO pg_owner_sessions VALUES(?,?,?,?)",
                   (audience, row["id"], digest(token), int(time.time()) + TTL))
        return token, auth._safe_user(row)


def resolve(token, audience):
    if not token or len(token) != 64:
        return None
    with auth._connection() as db:
        schema(db)
        row = db.execute("""SELECT u.* FROM pg_owner_sessions s
            JOIN pg_owner o ON s.user_id=o.user_id JOIN auth_users u ON o.user_id=u.id
            WHERE s.digest=? AND s.audience=? AND s.expires>? AND u.status='active'""",
            (digest(token), audience, int(time.time()))).fetchone()
        if audience == "studio" and not row and os.getenv("POLYGEN_DEMO_AUTH", "").strip().lower() == "true":
            row = db.execute("""SELECT u.* FROM pg_demo_sessions s
                JOIN pg_demo_users d ON s.user_id=d.user_id JOIN auth_users u ON d.user_id=u.id
                WHERE NOT EXISTS (SELECT 1 FROM pg_owner WHERE user_id=u.id) AND s.digest=? AND s.audience=? AND s.expires>? AND u.status='active'""",
                (digest(token), audience, int(time.time()))).fetchone()
        return auth._safe_user(row)


def revoke(token):
    with auth._connection() as db:
        schema(db)
        db.execute("DELETE FROM pg_owner_sessions WHERE digest=?", (digest(token),))
        db.execute("DELETE FROM pg_demo_sessions WHERE digest=?", (digest(token),))


def setup():
    if not sys.stdin.isatty():
        raise SystemExit("Use a private, interactive terminal.")
    with auth._connection() as db:
        schema(db)
        if db.execute("SELECT 1 FROM pg_owner").fetchone():
            raise SystemExit("Owner already enrolled.")
    print("Enrolling owner in", auth.DATABASE_PATH)
    email = input("Owner email (existing Studio email if applicable): ")
    password = getpass.getpass("Existing password or new passphrase (16+ characters): ")
    if password != getpass.getpass("Repeat password: "):
        raise SystemExit("Passwords differ.")
    seed = pyotp.random_base32()
    print("Add this private time-based key to your authenticator. Keep an offline recovery copy.")
    print(seed)
    try:
        enroll(email, password, seed, getpass.getpass("Current six-digit code: "))
    except ValueError as exc:
        raise SystemExit(str(exc))
    print("Owner enrolled. Sign in with the next code.")


if __name__ == "__main__":
    setup()
