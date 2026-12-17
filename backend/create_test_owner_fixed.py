#!/usr/bin/env python3
"""Create a test owner in the test_studio.db for Playwright tests."""
import os
import sys

# Use the test_studio.db
db_path = r"C:\Users\Admin\Projects\polygon\PolyGen\backend\test_studio.db"
os.environ['DATABASE_PATH'] = db_path
os.environ['POLYGEN_DATABASE_PATH'] = db_path
os.environ['POLYGEN_AUTH_JWT_SECRET'] = 'test-secret-for-e2e-testing-32-bytes-minimum'

print(f'DB Path: {db_path}')

# Now import app modules
sys.path.insert(0, '.')

import pyotp
from app import owner
from app.services import auth

# Verify database path
print(f'DATABASE_PATH from config: {auth.DATABASE_PATH}')

# Initialize auth tables
from app.services.auth import _connect
con = _connect()
try:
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
    con.commit()
finally:
    con.close()

# Enroll owner
seed = pyotp.random_base32()
email = 'test-owner@example.test'
password = 'testing-strong-passphrase-16chars'
owner.enroll(email, password, seed, pyotp.TOTP(seed).now())

# Get a fresh code and login
from types import SimpleNamespace
# Need to generate a new code since TOTP changes every 30 seconds
code = pyotp.TOTP(seed).now()
login = owner.Credentials(email=email, password=password, code=code)
token, _ = owner.login(login, SimpleNamespace(client=None), 'studio')

# Write token to file for Playwright to read
token_path = r"C:\Users\Admin\Projects\polygon\PolyGen\frontend\.playwright-token"
with open(token_path, 'w') as f:
    f.write(token)

# Also set env var for current process
os.environ['POLYGEN_BROWSER_SESSION'] = token

print(f'Token: {token}')
print(f'Token written to: {token_path}')
print(f'POLYGEN_BROWSER_SESSION set')