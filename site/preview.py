"""Start the local demo without using production DB, mail or checkout settings."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix="polygen-preview-") as tmp:
    env = os.environ.copy()
    env.update(POLYGEN_LOCAL_PREVIEW="1", POLYGEN_DATABASE_PATH=str(Path(tmp)/"preview.db"),
               POLYGEN_STORAGE_DIR=str(Path(tmp)/"storage"),
               RESEND_API_KEY="", STRIPE_SECRET_KEY="", SITE_WHATSAPP="")
    subprocess.run([sys.executable,"site/build.py"], cwd=root,check=True)
    subprocess.run([sys.executable,"-m","app.owner"],cwd=root/"backend",env=env,check=True)
    subprocess.run([sys.executable,"-m","uvicorn","app.public_site:app",
                    "--host","127.0.0.1","--port","8080","--no-proxy-headers"],
                   cwd=root/"backend",env=env,check=True)
