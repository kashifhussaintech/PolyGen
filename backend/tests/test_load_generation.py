"""Load test for generation endpoint with mocked HF Space."""
import asyncio
import time
import statistics
from uuid import uuid4

import httpx
import pytest
import secrets
from fastapi.testclient import TestClient

from app.main import app
from app import owner
from app.services import auth, jobs
from app.services import assets, storage
from app.api.routes import _generation_limits

EMAIL = "loadtest@example.com"
PASSWORD = secrets.token_urlsafe(24)


def pytest_configure(config):
    """Lower scrypt params for tests to avoid memory issues."""
    import app.services.auth as auth_module
    auth_module.PASSWORD_N = 2**10  # 1024 instead of 16384
    auth_module.PASSWORD_R = 8
    auth_module.PASSWORD_P = 1


class MockHFProvider:
    """Mock Hugging Face provider that returns a fake GLB file path."""

    def __init__(self, directory):
        self.directory = directory
        self.call_count = 0
        self.delay = 0.05  # Simulate 50ms processing

    def _create_client(self):
        return None

    def generate(self, prompt: str) -> str:
        self.call_count += 1
        # Create a minimal fake GLB file
        temp_dir = self.directory
        fake_glb = temp_dir / f"mock_output_{uuid4()}.glb"
        fake_glb.write_bytes(b"GLB" + b"\x00" * 100)
        return str(fake_glb)

    def generate_from_image(self, image_path: str) -> str:
        self.call_count += 1
        temp_dir = self.directory
        fake_glb = temp_dir / f"mock_img_output_{uuid4()}.glb"
        fake_glb.write_bytes(b"GLB" + b"\x00" * 100)
        return str(fake_glb)


@pytest.fixture
def load_test_env(tmp_path, monkeypatch):
    """Set up isolated environment with mocked HF provider."""
    # Use temp database
    test_db = tmp_path / "loadtest.db"
    monkeypatch.setattr(auth, "DATABASE_PATH", test_db)
    monkeypatch.setattr(auth, "AUTH_JWT_SECRET", secrets.token_hex(32))
    monkeypatch.setattr(jobs, "DATABASE_PATH", tmp_path / "jobs.db")
    monkeypatch.setattr(assets, "DATABASE_PATH", tmp_path / "assets.db")
    monkeypatch.setattr(storage, "STORAGE_DIR", tmp_path)
    monkeypatch.setattr(storage, "R2_ACCESS_KEY_ID", "")
    monkeypatch.delenv("POLYGEN_GENERATION_MAX_REQUESTS", raising=False)
    monkeypatch.delenv("POLYGEN_GENERATION_WINDOW_SECONDS", raising=False)

    # Mock the HF provider
    mock_provider = MockHFProvider(tmp_path)
    monkeypatch.setattr("app.services.orchestrator.HuggingFaceSpaceProvider", lambda: mock_provider)

    # Mock mesh validation to avoid needing real GLB files
    monkeypatch.setattr("app.services.storage.load_validated_meshes",
                        lambda path: ({"valid": True, "mesh_count": 1, "vertex_count": 100,
                                       "face_count": 200, "is_watertight": True, "bounds": [[-1,-1,-1],[1,1,1]]}, []))
    monkeypatch.setattr("app.services.storage.analyze_asset_quality",
                        lambda path, meshes: {"available": True, "score": 0.9})

    # Enroll owner and get auth token (studio audience for API access)
    import pyotp
    from types import SimpleNamespace

    # Use separate enrollment and login intervals, even at a wall-clock boundary.
    # Monkeypatch time in both owner and auth modules
    tick = 1_800_000_000
    time_mock = SimpleNamespace(time=lambda: tick)
    monkeypatch.setattr(owner, "time", time_mock)
    monkeypatch.setattr(auth, "time", time_mock)

    seed = pyotp.random_base32()
    totp = pyotp.TOTP(seed)
    owner.enroll(EMAIL, PASSWORD, seed, totp.at(tick))

    # Advance to next interval for login
    tick += 30
    time_mock_login = SimpleNamespace(time=lambda: tick)
    monkeypatch.setattr(owner, "time", time_mock_login)
    monkeypatch.setattr(auth, "time", time_mock_login)

    login = owner.Credentials(email=EMAIL, password=PASSWORD, code=totp.at(tick))
    token, _ = owner.login(login, SimpleNamespace(client=SimpleNamespace(host="127.0.0.1")), "studio")

    headers = {"Authorization": f"Bearer {token}"}

    return {"headers": headers, "mock_provider": mock_provider, "client": TestClient(app)}


async def make_request(ac: httpx.AsyncClient, headers: dict, i: int):
    """Make a single request and return timing/result."""
    start = time.perf_counter()
    try:
        resp = await ac.post("/api/jobs", json={"prompt": f"Load test prompt {i} a chair"}, headers=headers)
        elapsed = time.perf_counter() - start
        return {
            "index": i,
            "status": resp.status_code,
            "time": elapsed,
            "error": None if resp.status_code == 202 else resp.text
        }
    except Exception as e:
        elapsed = time.perf_counter() - start
        return {"index": i, "status": 0, "time": elapsed, "error": str(e)}


def test_load_generation_100_concurrent(load_test_env, monkeypatch):
    """Exercise the real upper bound with an isolated owner and mock provider."""
    monkeypatch.setenv("POLYGEN_GENERATION_MAX_REQUESTS", "100")
    headers = load_test_env["headers"]
    mock_provider = load_test_env["mock_provider"]

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://test", timeout=30.0) as client:
            return await asyncio.gather(*(make_request(client, headers, i) for i in range(100)))

    results = asyncio.run(run())

    # Analyze results
    successes = [r for r in results if r["status"] == 202]
    failures = [r for r in results if r["status"] != 202]
    times = [r["time"] for r in successes]

    print("\n=== LOAD TEST RESULTS (100 concurrent) ===")
    print(f"Success: {len(successes)}")
    print(f"Failure: {len(failures)}")
    if times:
        print(f"Response times (ms): min={min(times)*1000:.1f}, max={max(times)*1000:.1f}, "
              f"mean={statistics.mean(times)*1000:.1f}, median={statistics.median(times)*1000:.1f}")
    if failures:
        error_types = {}
        for f in failures:
            error_types[f["error"]] = error_types.get(f["error"], 0) + 1
        print(f"Error types: {error_types}")

    # Assert expectations
    assert len(successes) == 100, f"Expected 100 successes, got {len(successes)}"
    assert len(failures) == 0, f"Expected 0 failures, got {len(failures)}"
    assert mock_provider.call_count == 100, f"Mock provider called {mock_provider.call_count} times, expected 100"


def test_generation_policy(load_test_env, monkeypatch):
    assert _generation_limits() == (10, 300)
    monkeypatch.setenv("POLYGEN_GENERATION_MAX_REQUESTS", "999")
    monkeypatch.setenv("POLYGEN_GENERATION_WINDOW_SECONDS", "120")
    assert _generation_limits() == (100, 120)
    assert auth.CONSUME_RATE_LIMIT_MAX_ATTEMPTS_CEILING == 100


def test_shared_generation_limit(load_test_env, monkeypatch):
    client = load_test_env["client"]
    headers = load_test_env["headers"]
    monkeypatch.setattr("app.api.routes.run_generation", lambda *args: None)
    for _ in range(10):
        assert client.post("/api/jobs", headers=headers, json={"prompt": "A blue cup"}).status_code == 202
    for response in (
        client.post("/api/jobs/image", headers=headers, files={"image": ("cup.png", b"sample")}),
        client.post("/api/jobs", headers=headers, json={"prompt": "A red cup"}),
    ):
        assert response.status_code == 429
        assert response.headers["Retry-After"] == "300"


def test_rate_limit_login(load_test_env):
    """Verify login rate limiting triggers 429."""
    client = load_test_env["client"]

    # Make 8 failed login attempts
    for _ in range(8):
        resp = client.post("/api/auth/login", json={
            "email": EMAIL, "password": "wrong", "code": "000000"
        })
        assert resp.status_code == 401

    # 9th should be 429
    resp = client.post("/api/auth/login", json={
        "email": EMAIL, "password": "wrong", "code": "000000"
    })
    assert resp.status_code == 429
    assert "Retry-After" in resp.headers


def test_rate_limit_other_routes(load_test_env):
    """Check other routes have rate limiting."""
    client = load_test_env["client"]
    headers = load_test_env["headers"]

    # Test /jobs listing - should have some limit
    for _ in range(20):
        resp = client.get("/api/jobs", headers=headers)
        # Should not be 429 for normal usage
        assert resp.status_code != 429, "/api/jobs should not rate limit at 20 req"


def test_request_size_limits(load_test_env):
    """Verify request size limits exist."""
    client = load_test_env["client"]
    headers = load_test_env["headers"]

    # Try to submit a huge prompt (should be rejected by pydantic validation)
    huge_prompt = "x" * 2000  # Max is 1200
    resp = client.post("/api/jobs", json={"prompt": huge_prompt}, headers=headers)
    assert resp.status_code == 422  # Validation error

    # Test image upload size limit
    from app.services.image_validation import MAX_IMAGE_BYTES
    huge_image = b"x" * (MAX_IMAGE_BYTES + 100)
    resp = client.post("/api/jobs/image", files={"image": ("test.png", huge_image)}, headers=headers)
    # FastAPI returns 400 for oversized file uploads before validation
    assert resp.status_code in (400, 413, 422)  # Should reject oversized uploads


def test_request_size_limit_middleware(load_test_env):
    """Middleware returns 413 for body > MAX_REQUEST_SIZE."""
    client = load_test_env["client"]
    headers = load_test_env["headers"]
    # Send a JSON body larger than 11MB
    huge_body = {"prompt": "x" * (12 * 1024 * 1024)}
    resp = client.post("/api/jobs", json=huge_body, headers=headers)
    assert resp.status_code == 413
    assert resp.json()["detail"] == "Request body too large"


def test_request_timeout_middleware(load_test_env, monkeypatch):
    """Middleware returns 504 for slow requests (exempt paths excluded)."""
    # Lower timeout for test
    monkeypatch.setattr("app.main.REQUEST_TIMEOUT_SECONDS", 0.05)
    client = load_test_env["client"]
    headers = load_test_env["headers"]

    # Add a test-only slow endpoint to app for this test
    import app.main as main_module
    from fastapi import Response

    @main_module.app.get("/api/_test/slow")
    async def slow_endpoint():
        import asyncio
        await asyncio.sleep(0.2)  # Longer than 0.05s timeout
        return Response(content="ok")

    try:
        resp = client.get("/api/_test/slow")
        assert resp.status_code == 504
        assert resp.json()["detail"] == "Request timeout"
    finally:
        # Clean up test route
        main_module.app.router.routes = [r for r in main_module.app.router.routes if getattr(r, "path", "") != "/api/_test/slow"]

    # Verify exempt path logic works
    from app.main import _is_timeout_exempt
    assert _is_timeout_exempt("/api/assets/abc/download") is True
    assert _is_timeout_exempt("/api/foundry/workers/runs/xyz/context") is True
    assert _is_timeout_exempt("/api/jobs") is False