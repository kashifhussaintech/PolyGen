#!/usr/bin/env python
"""List all runs."""
import pyotp
import httpx

API_BASE = "http://127.0.0.1:8000/api"
EMAIL = "test@polygen.local"
PASSWORD = "TestPassphrase123456"
TOTP_SEED = "56ETRKFDR4CPKXL2MVDXMTMBN472ICDB"

def get_totp_code():
    return pyotp.TOTP(TOTP_SEED).now()

def login():
    code = get_totp_code()
    resp = httpx.post(f"{API_BASE}/auth/login",
                      json={'email': EMAIL, 'password': PASSWORD, 'code': code},
                      timeout=10)
    return resp.json()['access_token']

def main():
    token = login()
    headers = {'Authorization': f'Bearer {token}'}

    # Get all projects
    resp = httpx.get(f"{API_BASE}/foundry/projects", headers=headers, timeout=10)
    projects = resp.json().get('items', [])
    for p in projects:
        print(f'Project: {p["id"]} - {p["name"]}')
        # Get runs for this project
        resp2 = httpx.get(f"{API_BASE}/foundry/runs?project_id={p['id']}", headers=headers, timeout=10)
        runs = resp2.json().get('items', [])
        for r in runs:
            print(f'  Run: {r["id"]} - {r["status"]} - model: {r["model_id"]}')

if __name__ == "__main__":
    main()
