#!/usr/bin/env python
"""Run the worker once using environment variables from .env"""
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

# Load .env from project root
load_dotenv(Path(__file__).parent / ".env")

# Set up environment for worker - must include /api prefix
os.environ["POLYGEN_API_BASE_URL"] = os.getenv("POLYGEN_API_BASE_URL", "http://127.0.0.1:8000/api")
os.environ["POLYGEN_WORKER_TOKEN"] = os.getenv("POLYGEN_FOUNDRY_WORKER_TOKEN", "")
os.environ["PYTHONPATH"] = str(Path(__file__).parent / "worker")

# Import and run worker
sys.path.insert(0, str(Path(__file__).parent / "worker"))
from polygen_worker.__main__ import main

if __name__ == "__main__":
    sys.argv = ["polygen_worker", "--once"]
    sys.exit(main())
