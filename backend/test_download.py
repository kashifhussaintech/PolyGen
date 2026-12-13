#!/usr/bin/env python
"""Test dataset download endpoint."""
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

    # Create a new run
    payload = {'model_id': 'dd2fe372-1e23-4510-a640-16b050e493c7', 'dataset_id': '747c2a0d-fea3-4042-9f92-669b0c390b7a', 'parameters': {}}
    resp = httpx.post(f"{API_BASE}/foundry/runs", headers=headers, json=payload, timeout=10)
    print(f'Create run: {resp.status_code}')
    run = resp.json()
    run_id = run['id']
    print(f'Run ID: {run_id}')

    # Claim the run as worker
    worker_headers = {'X-PolyGen-Worker-Token': WORKER_TOKEN, 'Content-Type': 'application/json'}
    claim_payload = {'worker_id': 'test-worker', 'lease_seconds': 120, 'capabilities': [{'framework': 'scikit-learn', 'task_type': 'classification'}]}
    resp = httpx.post(f"{API_BASE}/foundry/workers/runs/claim", headers=worker_headers, json=claim_payload, timeout=10)
    print(f'Claim run: {resp.status_code}')
    claim = resp.json()
    print(f'Claim: {claim}')
    lease_token = claim.get('lease_token')

    # Download dataset
    download_headers = {'X-PolyGen-Worker-Token': WORKER_TOKEN, 'X-PolyGen-Lease-Token': lease_token}
    params = {'worker_id': 'test-worker'}
    resp = httpx.get(f"{API_BASE}/foundry/workers/runs/{run_id}/dataset", headers=download_headers, params=params, timeout=30)
    print(f'Download dataset: {resp.status_code}')
    print(f'Headers: {dict(resp.headers)}')
    print(f'Content length: {len(resp.content)}')
    print(f'First 100 bytes: {resp.content[:100]}')

if __name__ == "__main__":
    main()
