#!/usr/bin/env python
"""Cancel all queued runs except the latest."""
from owner_prompt import login
import httpx

API_BASE = "http://127.0.0.1:8000/api"

def main():
    token = login(API_BASE)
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
