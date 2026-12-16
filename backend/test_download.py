#!/usr/bin/env python
"""Test dataset download endpoint."""
from owner_prompt import login, worker_token
import httpx
import json

API_BASE = "http://127.0.0.1:8000/api"

def main():
    token = login(API_BASE)
    headers = {'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'}

    # Create a new run
    payload = {'model_id': 'dd2fe372-1e23-4510-a640-16b050e493c7', 'dataset_id': '747c2a0d-fea3-4042-9f92-669b0c390b7a', 'parameters': {}}
    resp = httpx.post(f"{API_BASE}/foundry/runs", headers=headers, json=payload, timeout=10)
    print(f'Create run: {resp.status_code}')
    run = resp.json()
    run_id = run['id']
    print(f'Run ID: {run_id}')

    # Claim the run as worker
    worker_headers = {'X-PolyGen-Worker-Token': worker_token(), 'Content-Type': 'application/json'}
    claim_payload = {'worker_id': 'test-worker', 'lease_seconds': 120, 'capabilities': [{'framework': 'scikit-learn', 'task_type': 'classification'}]}
    resp = httpx.post(f"{API_BASE}/foundry/workers/runs/claim", headers=worker_headers, json=claim_payload, timeout=10)
    print(f'Claim run: {resp.status_code}')
    claim = resp.json()
    lease_token = claim.get('lease_token')

    # Download dataset
    download_headers = {'X-PolyGen-Worker-Token': worker_token(), 'X-PolyGen-Lease-Token': lease_token}
    params = {'worker_id': 'test-worker'}
    resp = httpx.get(f"{API_BASE}/foundry/workers/runs/{run_id}/dataset", headers=download_headers, params=params, timeout=30)
    print(f'Download dataset: {resp.status_code}')
    print(f'Content length: {len(resp.content)}')

if __name__ == "__main__":
    main()
