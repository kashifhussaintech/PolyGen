"""Authentication primitives for PolyGen AI Model Foundry.

Uses stdlib scrypt password hashing, HS256 access tokens, and rotating opaque
refresh tokens. Set POLYGEN_AUTH_JWT_SECRET to a high-entropy secret (32+ bytes).
"""
import base64
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
import uuid
from contextlib import contextmanager

from app.core.config import AUTH_JWT_SECRET, DATABASE_PATH
from app.core.sqlite import connect_database

ISSUER = "polygen-api"
ACCESS_TOKEN_TTL_SECONDS = 900
REFRESH_TOKEN_TTL_SECONDS = 60 * 60 * 24 * 30
PASSWORD_N = 2**14
PASSWORD_R = 8
PASSWORD_P = 1
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{2,}$")


def _connect():
    con = connect_database(DATABASE_PATH)
    con.execute("""
        CREATE TABLE IF NOT EXISTS auth_users (
            id TEXT PRIMARY KEY,
            email TEXT NOT NULL COLLATE NOCASE UNIQUE,
            display_name TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS auth_refresh_sessions (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            token_hash TEXT NOT NULL UNIQUE,
            expires_at INTEGER NOT NULL,
            revoked_at INTEGER,
            created_at INTEGER NOT NULL,
            FOREIGN KEY(user_id) REFERENCES auth_users(id)
        )
    """)
    con.execute("CREATE INDEX IF NOT EXISTS idx_auth_refresh_user ON auth_refresh_sessions(user_id)")
    con.execute("""
        CREATE TABLE IF NOT EXISTS auth_rate_limits (
            key_hash TEXT PRIMARY KEY,
            window_started_at INTEGER NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0,
            blocked_until INTEGER NOT NULL DEFAULT 0,
            updated_at INTEGER NOT NULL
        )
    """)
    con.execute("CREATE INDEX IF NOT EXISTS idx_auth_rate_limit_blocked ON auth_rate_limits(blocked_until)")
    return con


@contextmanager
def _connection():
    con = _connect()
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def _now():
    return int(time.time())


def _b64(value):
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _unb64(value):
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _password_hash(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=PASSWORD_N, r=PASSWORD_R, p=PASSWORD_P,
        dklen=32, maxmem=64 * 1024 * 1024,
    )
    return "scrypt" + "$" + str(PASSWORD_N) + "$" + str(PASSWORD_R) + "$" + str(PASSWORD_P) + "$" + _b64(salt) + "$" + _b64(derived)


def _verify_password(password, encoded):
    try:
        algorithm, n, r, p, salt, expected = encoded.split("$", 5)
        if algorithm != "scrypt":
            return False
        actual = hashlib.scrypt(
            password.encode("utf-8"), salt=_unb64(salt), n=int(n), r=int(r), p=int(p),
            dklen=len(_unb64(expected)), maxmem=64 * 1024 * 1024,
        )
        return hmac.compare_digest(actual, _unb64(expected))
    except (ValueError, TypeError):
        return False


def _require_secret():
    if not AUTH_JWT_SECRET or len(AUTH_JWT_SECRET.encode("utf-8")) < 32:
        raise RuntimeError("Set POLYGEN_AUTH_JWT_SECRET to a random secret of at least 32 bytes")


def _create_access_token(user_id):
    _require_secret()
    now = _now()
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "iss": ISSUER, "sub": user_id, "iat": now,
        "exp": now + ACCESS_TOKEN_TTL_SECONDS, "jti": str(uuid.uuid4()),
    }
    body = f"{_b64(json.dumps(header, separators=(',', ':')).encode())}.{_b64(json.dumps(payload, separators=(',', ':')).encode())}"
    signature = hmac.new(AUTH_JWT_SECRET.encode(), body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_b64(signature)}"


def decode_access_token(token):
    _require_secret()
    try:
        header_part, payload_part, signature_part = token.split(".")
        body = f"{header_part}.{payload_part}"
        expected = hmac.new(AUTH_JWT_SECRET.encode(), body.encode("ascii"), hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _unb64(signature_part)):
            raise ValueError("Invalid token signature")
        header = json.loads(_unb64(header_part))
        payload = json.loads(_unb64(payload_part))
        if header != {"alg": "HS256", "typ": "JWT"}:
            raise ValueError("Unsupported token algorithm")
        if payload.get("iss") != ISSUER or not payload.get("sub"):
            raise ValueError("Invalid token issuer or subject")
        if not isinstance(payload.get("exp"), int) or payload["exp"] <= _now():
            raise ValueError("Access token expired")
        if not isinstance(payload.get("iat"), int) or payload["iat"] > _now() + 60:
            raise ValueError("Invalid token issue time")
        return payload["sub"]
    except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid or expired access token") from exc


def _safe_user(row):
    if row is None:
        return None
    return {"id": row["id"], "email": row["email"], "display_name": row["display_name"],
            "status": row["status"], "created_at": row["created_at"]}


def get_user(user_id):
    with _connection() as con:
        row = con.execute("SELECT * FROM auth_users WHERE id=?", (user_id,)).fetchone()
    return _safe_user(row)


def get_user_by_email(email):
    with _connection() as con:
        row = con.execute("SELECT * FROM auth_users WHERE email=?", (email.strip().lower(),)).fetchone()
    return dict(row) if row else None


def _mint_refresh_token(con, user_id):
    token = secrets.token_urlsafe(48)
    now = _now()
    con.execute(
        "INSERT INTO auth_refresh_sessions(id,user_id,token_hash,expires_at,created_at) VALUES(?,?,?,?,?)",
        (str(uuid.uuid4()), user_id, hashlib.sha256(token.encode()).hexdigest(),
         now + REFRESH_TOKEN_TTL_SECONDS, now),
    )
    return token


def _issue_tokens(user_id):
    _require_secret()
    con = _connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        refresh = _mint_refresh_token(con, user_id)
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return {"access_token": _create_access_token(user_id), "refresh_token": refresh,
            "token_type": "bearer", "expires_in": ACCESS_TOKEN_TTL_SECONDS, "user": get_user(user_id)}


def register_user(email, password, display_name):
    _require_secret()
    email = (email or "").strip().lower()
    display_name = (display_name or "").strip()
    if not EMAIL_RE.fullmatch(email):
        raise ValueError("A valid email address is required")
    if len(password or "") < 12 or len(password) > 256:
        raise ValueError("Password must contain 12 to 256 characters")
    if len(display_name) < 1 or len(display_name) > 120:
        raise ValueError("Display name must contain 1 to 120 characters")
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    user_id = str(uuid.uuid4())
    encoded = _password_hash(password)
    con = _connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        con.execute(
            "INSERT INTO auth_users(id,email,display_name,password_hash,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
            (user_id, email, display_name, encoded, "active", now, now),
        )
        con.commit()
    except sqlite3.IntegrityError as exc:
        con.rollback()
        raise ValueError("An account with this email already exists") from exc
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return _issue_tokens(user_id)


def login_user(email, password):
    _require_secret()
    user = get_user_by_email(email or "")
    encoded = user["password_hash"] if user else _password_hash("not-the-user-password")
    valid = _verify_password(password or "", encoded)
    if not user or not valid or user["status"] != "active":
        raise PermissionError("Invalid email or password")
    return _issue_tokens(user["id"])


def refresh_tokens(refresh_token):
    _require_secret()
    if not isinstance(refresh_token, str) or len(refresh_token) < 32 or len(refresh_token) > 256:
        raise PermissionError("Invalid refresh token")
    token_hash = hashlib.sha256(refresh_token.encode()).hexdigest()
    now = _now()
    con = _connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute(
            """SELECT sessions.*
               FROM auth_refresh_sessions AS sessions
               JOIN auth_users AS users ON users.id=sessions.user_id
               WHERE sessions.token_hash=? AND sessions.revoked_at IS NULL
                 AND sessions.expires_at>? AND users.status='active'""",
            (token_hash, now),
        ).fetchone()
        if row is None:
            raise PermissionError("Refresh token is invalid or expired")
        con.execute("UPDATE auth_refresh_sessions SET revoked_at=? WHERE id=? AND revoked_at IS NULL", (now, row["id"]))
        new_refresh = _mint_refresh_token(con, row["user_id"])
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return {"access_token": _create_access_token(row["user_id"]), "refresh_token": new_refresh,
            "token_type": "bearer", "expires_in": ACCESS_TOKEN_TTL_SECONDS,
            "user": get_user(row["user_id"])}


def revoke_refresh_token(refresh_token):
    if not isinstance(refresh_token, str) or not refresh_token:
        return False
    token_hash = hashlib.sha256(refresh_token.encode()).hexdigest()
    with _connection() as con:
        changed = con.execute(
            "UPDATE auth_refresh_sessions SET revoked_at=? WHERE token_hash=? AND revoked_at IS NULL",
            (_now(), token_hash),
        ).rowcount
    return changed == 1


def revoke_refresh_token_for_user(refresh_token, user_id):
    """Revoke a refresh session only when it belongs to the authenticated user."""
    if not isinstance(refresh_token, str) or not refresh_token:
        return False
    if not isinstance(user_id, str) or not user_id:
        return False
    token_hash = hashlib.sha256(refresh_token.encode()).hexdigest()
    with _connection() as con:
        changed = con.execute(
            """UPDATE auth_refresh_sessions SET revoked_at=?
               WHERE token_hash=? AND user_id=? AND revoked_at IS NULL""",
            (_now(), token_hash, user_id),
        ).rowcount
    return changed == 1


def _rate_key(identity):
    if not isinstance(identity, str) or not identity.strip():
        raise ValueError("Rate-limit identity is required")
    return hashlib.sha256(identity.strip().lower().encode("utf-8")).hexdigest()


def check_rate_limit(identity):
    key_hash = _rate_key(identity)
    now = _now()
    with _connection() as con:
        row = con.execute(
            "SELECT blocked_until FROM auth_rate_limits WHERE key_hash=?",
            (key_hash,),
        ).fetchone()
    if row and row["blocked_until"] > now:
        retry_after = row["blocked_until"] - now
        raise PermissionError(f"Too many attempts. Try again in {retry_after} seconds.")


def record_rate_limit_failure(identity, max_attempts=10, window_seconds=900, block_seconds=900):
    if not 1 <= max_attempts <= 100 or not 1 <= window_seconds <= 86400 or not 1 <= block_seconds <= 86400:
        raise ValueError("Invalid rate-limit policy")
    key_hash = _rate_key(identity)
    now = _now()
    with _connection() as con:
        row = con.execute(
            "SELECT * FROM auth_rate_limits WHERE key_hash=?",
            (key_hash,),
        ).fetchone()
        if row is None or now - row["window_started_at"] >= window_seconds:
            started, attempts, blocked = now, 1, 0
        else:
            started = row["window_started_at"]
            attempts = row["attempts"] + 1
            blocked = max(row["blocked_until"], now + block_seconds if attempts >= max_attempts else 0)
        con.execute(
            """INSERT INTO auth_rate_limits(key_hash,window_started_at,attempts,blocked_until,updated_at)
               VALUES(?,?,?,?,?)
               ON CONFLICT(key_hash) DO UPDATE SET window_started_at=excluded.window_started_at,
                   attempts=excluded.attempts, blocked_until=excluded.blocked_until, updated_at=excluded.updated_at""",
            (key_hash, started, attempts, blocked, now),
        )
    if blocked > now:
        raise PermissionError(f"Too many attempts. Try again in {blocked - now} seconds.")


# Shared ceiling with routes.py so no env value can cause ValueError
CONSUME_RATE_LIMIT_MAX_ATTEMPTS_CEILING = 100

def consume_rate_limit(identity, max_attempts=5, window_seconds=3600):
    """Count a request before an expensive or abuse-prone operation."""
    if not 1 <= max_attempts <= CONSUME_RATE_LIMIT_MAX_ATTEMPTS_CEILING or not 1 <= window_seconds <= 86400:
        raise ValueError("Invalid rate-limit policy")
    key_hash = _rate_key(identity)
    now = _now()
    blocked_until = 0
    with _connection() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT * FROM auth_rate_limits WHERE key_hash=?", (key_hash,)).fetchone()
        if row and row["blocked_until"] > now:
            retry_after = row["blocked_until"] - now
            raise PermissionError(f"Too many attempts. Try again in {retry_after} seconds.")
        if row is None or now - row["window_started_at"] >= window_seconds:
            started, attempts = now, 1
        else:
            started, attempts = row["window_started_at"], row["attempts"] + 1
        blocked_until = now + window_seconds if attempts > max_attempts else 0
        con.execute(
            """INSERT INTO auth_rate_limits(key_hash,window_started_at,attempts,blocked_until,updated_at)
               VALUES(?,?,?,?,?)
               ON CONFLICT(key_hash) DO UPDATE SET window_started_at=excluded.window_started_at,
                   attempts=excluded.attempts, blocked_until=excluded.blocked_until, updated_at=excluded.updated_at""",
            (key_hash, started, attempts, blocked_until, now),
        )
    # Commit the new block before notifying the client; raising inside this
    # transaction context would roll back the rate-limit record.
    if blocked_until > now:
        raise PermissionError(f"Too many attempts. Try again in {blocked_until - now} seconds.")

def clear_rate_limit(identity):
    key_hash = _rate_key(identity)
    with _connection() as con:
        con.execute("DELETE FROM auth_rate_limits WHERE key_hash=?", (key_hash,))
