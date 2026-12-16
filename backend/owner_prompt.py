"""Private local authentication for operator scripts."""
import getpass
import sys
import warnings
from urllib.parse import urlsplit

import httpx


def login(base):
    if not sys.stdin.isatty() or urlsplit(base).hostname not in {"127.0.0.1", "localhost"}:
        raise SystemExit("Requires a private local terminal and local API.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        payload = {
            "email": input("Owner email: ").strip(),
            "password": getpass.getpass("Password: "),
            "code": getpass.getpass("Fresh authenticator code: "),
        }
    response = httpx.post(base + "/auth/login", json=payload, trust_env=False, timeout=15)
    if response.status_code != 200:
        raise SystemExit(f"Login failed (HTTP {response.status_code}).")
    return response.json()["access_token"]


def worker_token():
    from app.core.config import FOUNDRY_WORKER_TOKEN
    if not FOUNDRY_WORKER_TOKEN:
        raise SystemExit("Configure the local Foundry worker credential first.")
    return FOUNDRY_WORKER_TOKEN
