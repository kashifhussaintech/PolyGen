import pytest

from app.services import auth


def test_login_failures_are_rate_limited_and_can_be_cleared(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "DATABASE_PATH", tmp_path / "rate-limit.db")
    identity = "login:127.0.0.1:user@example.test"

    auth.check_rate_limit(identity)
    auth.record_rate_limit_failure(identity, max_attempts=3, window_seconds=60, block_seconds=60)
    auth.check_rate_limit(identity)
    auth.record_rate_limit_failure(identity, max_attempts=3, window_seconds=60, block_seconds=60)
    auth.check_rate_limit(identity)
    with pytest.raises(PermissionError, match="Too many attempts"):
        auth.record_rate_limit_failure(identity, max_attempts=3, window_seconds=60, block_seconds=60)
    with pytest.raises(PermissionError, match="Too many attempts"):
        auth.check_rate_limit(identity)

    auth.clear_rate_limit(identity)
    auth.check_rate_limit(identity)


def test_registration_request_rate_limit_blocks_after_configured_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "DATABASE_PATH", tmp_path / "registration-rate.db")
    identity = "register:127.0.0.1"
    auth.consume_rate_limit(identity, max_attempts=2, window_seconds=60)
    auth.consume_rate_limit(identity, max_attempts=2, window_seconds=60)
    with pytest.raises(PermissionError, match="Too many attempts"):
        auth.consume_rate_limit(identity, max_attempts=2, window_seconds=60)
