#!/usr/bin/env python
"""Test owner login via API."""
import pyotp
import httpx

seed = '56ETRKFDR4CPKXL2MVDXMTMBN472ICDB'
code = pyotp.TOTP(seed).now()
print(f'Code: {code}')

resp = httpx.post('http://127.0.0.1:8000/api/auth/login',
                  json={'email': 'test@polygen.local', 'password': 'TestPassphrase123456', 'code': code},
                  timeout=10)
print(f'Status: {resp.status_code}')
print(f'Response: {resp.json()}')
