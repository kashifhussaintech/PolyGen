#!/usr/bin/env python
"""List all runs."""
from owner_prompt import login
import httpx

API_BASE = "http://127.0.0.1:8000/api"

def main():
    token = login(API_BASE)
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
