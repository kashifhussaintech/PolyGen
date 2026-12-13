import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
try:
    from dotenv import load_dotenv
    load_dotenv(BASE_DIR.parent / ".env", override=False)
except ImportError:
    pass

STORAGE_DIR = Path(os.getenv("POLYGEN_STORAGE_DIR", str(BASE_DIR / "storage" / "assets"))).resolve()
STORAGE_DIR.mkdir(parents=True, exist_ok=True)
DATABASE_PATH = Path(os.getenv("POLYGEN_DATABASE_PATH", str(BASE_DIR / "data" / "polygen.db"))).resolve()
DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
GENERATION_PROVIDER = os.getenv("POLYGEN_GENERATION_PROVIDER", "huggingface_space").strip().lower()
HF_SPACE_ID = os.getenv("POLYGEN_HF_SPACE_ID", "").strip()
HF_TOKEN = os.getenv("HF_TOKEN", "").strip()
FOUNDRY_WORKER_TOKEN = os.getenv("POLYGEN_FOUNDRY_WORKER_TOKEN", "").strip()
if len(FOUNDRY_WORKER_TOKEN) < 32 or not FOUNDRY_WORKER_TOKEN.isascii():
    FOUNDRY_WORKER_TOKEN = ""
FOUNDRY_LOCAL_TREES = os.getenv("POLYGEN_FOUNDRY_LOCAL_TREES", "").strip().lower() == "true"
try:
    HF_CLIENT_TIMEOUT_SECONDS = max(30, min(900, int(os.getenv("POLYGEN_HF_CLIENT_TIMEOUT_SECONDS", "300"))))
except ValueError:
    HF_CLIENT_TIMEOUT_SECONDS = 300
HF_API_NAME = os.getenv("POLYGEN_HF_API_NAME", "/generate").strip()
HF_IMAGE_API_NAME = os.getenv("POLYGEN_HF_IMAGE_API_NAME", "/generate_from_image").strip()
R2_ACCOUNT_ID = os.getenv("R2_ACCOUNT_ID", "").strip()
R2_ACCESS_KEY_ID = os.getenv("R2_ACCESS_KEY_ID", "").strip()
R2_SECRET_ACCESS_KEY = os.getenv("R2_SECRET_ACCESS_KEY", "").strip()
R2_BUCKET = os.getenv("R2_BUCKET", "polygen-assets").strip()
FOUNDRY_LOCAL = not all((
    os.getenv("POLYGEN_API_BASE_URL", "").strip(), R2_ACCOUNT_ID,
    R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET,
))
R2_ENDPOINT = f"https://{R2_ACCOUNT_ID}.r2.cloudflarestorage.com" if R2_ACCOUNT_ID else ""

CORS_ORIGINS = [origin.strip() for origin in os.getenv("POLYGEN_CORS_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173,https://localhost,http://localhost").split(",") if origin.strip()]

# User authentication: configure a unique, random secret with at least 32 bytes.
AUTH_JWT_SECRET = os.getenv("POLYGEN_AUTH_JWT_SECRET", "").strip()
