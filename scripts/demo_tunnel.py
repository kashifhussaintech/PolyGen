"""Expose the local PolyGen API for a temporary phone test."""
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

BASE = "http://127.0.0.1:8000"


def healthy():
    try:
        with urlopen(BASE + "/api/health", timeout=2) as response:
            info = json.load(response)
    except OSError:
        return False
    if info.get("service") != "polygen-api" or info.get("status") != "healthy":
        raise SystemExit("Port 8000 is not a healthy PolyGen API.")
    return True


def main():
    binary = shutil.which("cloudflared")
    if not binary:
        raise SystemExit("Install with: winget install --id Cloudflare.cloudflared -e")
    backend = tunnel = None
    try:
        if not healthy():
            backend = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
                 "--port", "8000", "--no-access-log"],
                cwd=Path(__file__).resolve().parents[1] / "backend",
            )
            deadline = time.monotonic() + 60
            while not healthy():
                if backend.poll() is not None or time.monotonic() >= deadline:
                    raise SystemExit("Backend failed to start on port 8000.")
                time.sleep(.5)
        print("Opening public HTTPS access to the API. Press Ctrl+C to stop.", flush=True)
        tunnel = subprocess.Popen(
            [binary, "tunnel", "--url", BASE], stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, errors="replace",
        )
        for line in tunnel.stdout:
            match = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com\b", line)
            if match:
                print("Server URL:", match.group(), flush=True)
        if tunnel.wait():
            raise SystemExit("Tunnel stopped. Check cloudflared and network connectivity.")
    except KeyboardInterrupt:
        pass
    finally:
        for process in (tunnel, backend):
            if process and process.poll() is None:
                process.terminate()
                process.wait()


if __name__ == "__main__":
    main()
