#!/usr/bin/env python
"""Programmatically enroll a test owner for Foundry testing."""
import pyotp
import sys
sys.path.insert(0, str(__import__('pathlib').Path(__file__).parent))
from app import owner

# Test credentials
email = "test@polygen.local"
password = "TestPassphrase123456"  # 22 chars, meets 16+ requirement
seed = pyotp.random_base32()

print(f"TOTP Seed: {seed}")

# Generate a valid TOTP code for current time step
totp = pyotp.TOTP(seed)
code = totp.now()
print(f"Current code: {code}")

try:
    uid = owner.enroll(email, password, seed, code)
    print(f"Owner enrolled successfully! User ID: {uid}")
    print(f"Email: {email}")
    print(f"Password: {password}")
    print(f"TOTP Seed: {seed}")
    print(f"Use this seed in your authenticator app for future logins.")
except ValueError as e:
    print(f"Enrollment failed: {e}")
    sys.exit(1)
