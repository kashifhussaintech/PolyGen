from pathlib import Path
import subprocess
import sys

from fastapi.testclient import TestClient
from app.public_site import app


def test_no_studio_routes():
    paths = {getattr(route, "path", "") for route in app.routes}
    assert not paths.intersection({"/api/jobs","/api/assets","/docs","/api/auth/login"})
    assert TestClient(app).get("/healthz").headers["x-content-type-options"] == "nosniff"


def test_public_build(tmp_path):
    from shutil import copytree
    directory = Path(__file__).resolve().parents[2] / "site"
    copytree(directory, tmp_path / "site")
    build = tmp_path / "site" / "build.py"
    subprocess.run([sys.executable,str(build),"--origin","https://example.org",
                    "--studio","https://app.example.org"], check=True)
    dist = build.parent / "dist"
    assert "https://app.example.org/#foundry" in (dist / "index.html").read_text(encoding="utf8")
    assert "https://example.org/sitemap.xml" in (dist / "robots.txt").read_text()
    assert all(page.read_text(encoding="utf8").count("<h1>")==1 for page in dist.glob("*.html"))
    assert not list(dist.glob("*.py"))
