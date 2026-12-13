#!/usr/bin/env python
"""Cancel all queued runs except the latest."""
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
    headers = {'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'}

    # Get all projects
    resp = httpx.get(f"{API_BASE}/foundry/projects", headers=headers, timeout=10)
    projects = resp.json().get('items', [])

    for p in projects:
        # Get runs for this project
        resp2 = httpx.get(f"{API_BASE}/foundry/runs?project_id={p['id']}", headers=headers, timeout=10)
        runs = resp2.json().get('items', [])

        # Filter queued runs
        queued_runs = [r for r in runs if r['status'] == 'queued']

        if len(queued_runs) <= 1:
            for r in queued_runs:
                print(f"Keeping {r['id']} ({r['status']}) - only queued run")
            continue

        # Sort by created_at descending (newest first)
        queued_runs.sort(key=lambda r: r['created_at'], reverse=True)

        # Keep the newest, cancel the rest
        newest = queued_runs[0]
        print(f"Keeping {newest['id']} ({newest['status']}) - newest queued run")

        for r in queued_runs[1:]:
            cancel_resp = httpx.post(f"{API_BASE}/foundry/runs/{r['id']}/cancel", headers=headers, timeout=10)
            print(f"Cancelled {r['id']}: {cancel_resp.status_code}")

if __name__ == "__main__":
    main()