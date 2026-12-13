#!/usr/bin/env python
"""Test dataset download endpoint with claimed run."""
import pyotp
import httpx
import json

API_BASE = "http://127.0.0.1:8000/api"
EMAIL = "test@polygen.local"
PASSWORD = "TestPassphrase123456"
TOTP_SEED = "56ETRKFDR4CPKXL2MVDXMTMBN472ICDB"
WORKER_TOKEN = "gVW2V_Kc99zUBIUHNpiZVAdulpcibVTZJE81jGr5Ew_I1nTftmDW4A_pYC7weldOaUnl85mS5dwbvXmQM0R_Mw"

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

    # Claim a run as worker
    worker_headers = {'X-PolyGen-Worker-Token': WORKER_TOKEN, 'Content-Type': 'application/json'}
    claim_payload = {'worker_id': 'test-worker-2', 'lease_seconds': 120, 'capabilities': [{'framework': 'scikit-learn', 'task_type': 'classification'}]}
    resp = httpx.post(f"{API_BASE}/foundry/workers/runs/claim", headers=worker_headers, json=claim_payload, timeout=10)
    print(f'Claim run: {resp.status_code}')
    claim = resp.json()
    print(f'Claim: {json.dumps(claim, indent=2)}')
    run_id = claim['id']
    lease_token = claim['lease_token']
    dataset_id = claim['dataset_id']

    # Download dataset
    download_headers = {'X-PolyGen-Worker-Token': WORKER_TOKEN, 'X-PolyGen-Lease-Token': lease_token}
    params = {'worker_id': 'test-worker-2'}
    resp = httpx.get(f"{API_BASE}/foundry/workers/runs/{run_id}/dataset", headers=download_headers, params=params, timeout=30)
    print(f'Download dataset: {resp.status_code}')
    print(f'Headers: {dict(resp.headers)}')
    print(f'Content length: {len(resp.content)}')
    print(f'First 200 bytes: {resp.content[:200]}')
    if resp.status_code == 200:
        print("SUCCESS: Dataset downloaded correctly!")
    else:
        print(f"Response: {resp.text}")

if __name__ == "__main__":
    main()
