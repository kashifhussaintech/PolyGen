#!/usr/bin/env python3
"""Create a test owner in a temporary database for Playwright tests."""
import os
import sys
import tempfile

# Set DATABASE_PATH BEFORE importing any app modules
temp_dir = tempfile.mkdtemp(prefix='test-db-')
db_path = os.path.join(temp_dir, 'test.db')
os.environ['DATABASE_PATH'] = db_path
os.environ['POLYGEN_DATABASE_PATH'] = db_path

# Also need to set a JWT secret for auth
os.environ['POLYGEN_AUTH_JWT_SECRET'] = 'test-secret-key-that-is-at-least-32-bytes-long!!'

print(f'DB Path: {db_path}')
print(f'Temp dir: {temp_dir}')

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
login = owner.Credentials(email=email, password=password, code=pyotp.TOTP(seed).now())
token, _ = owner.login(login, SimpleNamespace(client=None), 'studio')

# Write token to file
token_path = os.path.join(temp_dir, 'token.txt')
with open(token_path, 'w') as f:
    f.write(token)

# Also write the temp dir path for cleanup
info_path = os.path.join(temp_dir, 'info.txt')
with open(info_path, 'w') as f:
    f.write(f'{token}\n{temp_dir}\n')

print(f'Token: {token}')
print(f'Temp dir: {temp_dir}')
print(f'Token file: {token_path}')