#!/usr/bin/env python3
"""Start test backend with correct environment."""
import os
import sys
import subprocess

os.environ['POLYGEN_DATABASE_PATH'] = r'C:\Users\Admin\AppData\Local\Temp\test-db-jfifcnbj\test.db'
os.environ['POLYGEN_AUTH_JWT_SECRET'] = 'test-secret-key-that-is-at-least-32-bytes-long!!'
os.environ['PYTHONPATH'] = '.'

# Start uvicorn
subprocess.run([
    sys.executable, '-m', 'uvicorn',
    'app.main:app',
    '--host', '127.0.0.1',
    '--port', '8002'
], env=os.environ)