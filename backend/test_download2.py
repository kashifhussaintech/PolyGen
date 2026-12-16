#!/usr/bin/env python
"""Test dataset download endpoint with claimed run."""
from owner_prompt import login, worker_token
import httpx
import json

API_BASE = "http://127.0.0.1:8000/api"

def main():
    token = login(API_BASE)
    headers = {'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'}

    # Claim a run as worker
    worker_headers = {'X-PolyGen-Worker-Token': worker_token(), 'Content-Type': 'application/json'}
    claim_payload = {'worker_id': 'test-worker-2', 'lease_seconds': 120, 'capabilities': [{'framework': 'scikit-learn', 'task_type': 'classification'}]}
    resp = httpx.post(f"{API_BASE}/foundry/workers/runs/claim", headers=worker_headers, json=claim_payload, timeout=10)
    print(f'Claim run: {resp.status_code}')
    claim = resp.json()
    run_id = claim['id']
    lease_token = claim['lease_token']
    dataset_id = claim['dataset_id']

    # Download dataset
    download_headers = {'X-PolyGen-Worker-Token': worker_token(), 'X-PolyGen-Lease-Token': lease_token}
    params = {'worker_id': 'test-worker-2'}
    resp = httpx.get(f"{API_BASE}/foundry/workers/runs/{run_id}/dataset", headers=download_headers, params=params, timeout=30)
    print(f'Download dataset: {resp.status_code}')
    print(f'Content length: {len(resp.content)}')
    if resp.status_code == 200:
        print("SUCCESS: Dataset downloaded correctly!")

if __name__ == "__main__":
    main()
