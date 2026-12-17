import secrets
from types import SimpleNamespace

import pyotp
import pytest
from fastapi import HTTPException

from app import owner, recover_owner
from app.services import auth


def test_local_recovery(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "DATABASE_PATH", tmp_path / "owner.db")
    tick = 1800000000
    clock = SimpleNamespace(time=lambda: tick)
    monkeypatch.setattr(owner, "time", clock)
    monkeypatch.setattr(recover_owner, "time", clock)
    email = "owner@example.test"
    old, new = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    first, second = pyotp.random_base32(), pyotp.random_base32()
    uid = owner.enroll(email, old, first, pyotp.TOTP(first).at(tick))

    def login(password, seed):
        data = owner.Credentials(email=email, password=password, code=pyotp.TOTP(seed).at(tick))
        return owner.login(data, SimpleNamespace(client=None), "studio")[0]

    session = login(old, first)
    with pytest.raises(SystemExit):
        recover_owner.replace_factors(uid, new, second, pyotp.TOTP(second).at(tick))
    with auth._connection() as db:
        db.execute("UPDATE auth_users SET password_hash='disabled' WHERE id=?", (uid,))
    with pytest.raises(ValueError):
        recover_owner.replace_factors(uid, new, second, "invalid")
    recover_owner.replace_factors(uid, new, second, pyotp.TOTP(second).at(tick))
    assert owner.resolve(session, "studio") is None
    with pytest.raises(HTTPException):
        login(new, second)
    tick += 30
    while pyotp.TOTP(first).at(tick) == pyotp.TOTP(second).at(tick):
        tick += 30
    for password, seed in [(old, second), (new, first)]:
        with pytest.raises(HTTPException) as error:
            login(password, seed)
        assert error.value.status_code == 401
    current = login(new, second)
    assert owner.resolve(current, "studio")["id"] == uid
    owner.revoke(current)
    assert owner.resolve(current, "studio") is None


@pytest.mark.parametrize("length", [19, 257])
def test_invalid_password_stops_before_qr(tmp_path, monkeypatch, length):
    monkeypatch.setattr(auth, "DATABASE_PATH", tmp_path / "owner.db")
    auth.DATABASE_PATH.touch()
    monkeypatch.setattr(recover_owner, "disabled_owner", lambda db: {"id": "test"})
    monkeypatch.setattr(recover_owner, "sys", SimpleNamespace(
        stdin=SimpleNamespace(isatty=lambda: True), stdout=SimpleNamespace(isatty=lambda: True)))
    monkeypatch.setattr("builtins.input", lambda prompt: "ROTATE")
    answers = iter(["x" * length])
    monkeypatch.setattr(recover_owner.getpass, "getpass", lambda prompt: next(answers))
    monkeypatch.setattr(recover_owner, "scan", lambda seed: pytest.fail("Unexpected QR"))
    with pytest.raises(SystemExit, match="No changes made"):
        recover_owner.main()
