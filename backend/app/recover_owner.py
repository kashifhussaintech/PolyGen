"""Private terminal recovery for a locally disabled owner. No network endpoint."""
import getpass
import sys
import time
import warnings
from types import SimpleNamespace

import pyotp
from fastapi import HTTPException

from app import owner
from app.services import auth


def disabled_owner(db):
    row = db.execute("""SELECT id, email FROM auth_users JOIN pg_owner ON id=user_id
                        WHERE password_hash='disabled' AND status='active'""").fetchone()
    if not row:
        raise SystemExit("No disabled owner in this database. No changes made.")
    return row


def validate_password(password):
    if not 20 <= len(password) <= 256 or not password.strip():
        raise ValueError("Use a new 20–256 character password.")


def replace_factors(uid, password, seed, code):
    validate_password(password)
    password_hash = auth._password_hash(password)
    with auth._connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if disabled_owner(db)["id"] != uid:
            raise ValueError("Owner changed. No changes made.")
        step = int(time.time()) // 30
        if not pyotp.TOTP(seed).verify(code, for_time=step * 30):
            raise ValueError("Code rejected. Discard this QR entry and start again.")
        db.execute("UPDATE auth_users SET password_hash=?, updated_at=datetime('now') WHERE id=?",
                   (password_hash, uid))
        db.execute("UPDATE pg_owner SET seed=?, last_step=? WHERE user_id=?", (seed, step, uid))
        db.execute("DELETE FROM pg_owner_sessions")
        db.execute("UPDATE auth_refresh_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL",
                   (int(time.time()), uid))


def scan(seed):
    import tkinter as tk
    import qrcode

    qr = qrcode.QRCode(border=4)
    qr.add_data(pyotp.TOTP(seed).provisioning_uri(name="Owner", issuer_name="PolyGen"))
    matrix = qr.get_matrix()
    window = tk.Tk()
    window.title("PolyGen — scan privately, then close this window")
    size = 8 * len(matrix)
    canvas = tk.Canvas(window, width=size, height=size, bg="white", highlightthickness=0)
    canvas.pack()
    for y, row in enumerate(matrix):
        for x, dark in enumerate(row):
            if dark:
                canvas.create_rectangle(x*8, y*8, x*8+8, y*8+8, fill="black", width=0)
    tk.Button(window, text="I scanned the QR code — continue", command=window.destroy).pack(pady=8)
    window.lift()
    window.attributes("-topmost", True)
    window.after(1500, lambda: window.attributes("-topmost", False))
    try:
        window.mainloop()
    finally:
        try:
            window.destroy()
        except tk.TclError:
            pass  # Already closed by the user.


def main():
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise SystemExit("Use a private interactive terminal.")
    warnings.simplefilter("error", getpass.GetPassWarning)
    print("Database", auth.DATABASE_PATH)
    if not auth.DATABASE_PATH.is_file():
        raise SystemExit("Database missing.")
    with auth._connection() as db:
        row = disabled_owner(db)
    if input("Type ROTATE to recover this disabled owner: ") != "ROTATE":
        return
    password = getpass.getpass("New unique password (20–256 characters): ")
    try:
        validate_password(password)
    except ValueError as exc:
        raise SystemExit(f"{exc} No changes made. Restart recovery.") from None
    if password != getpass.getpass("Repeat new password: "):
        raise SystemExit("Passwords differ. No changes made.")
    seed = pyotp.random_base32()
    print("Scan the PolyGen QR code in your authenticator app, then close the QR window.")
    print("If the window is hidden, use Alt+Tab to find it. Return here to enter the code.")
    try:
        scan(seed)
        code = getpass.getpass("Code from the new authenticator entry: ")
    except KeyboardInterrupt:
        raise SystemExit("Recovery cancelled. No changes saved. Restart and scan the new QR code.") from None
    try:
        replace_factors(row["id"], password, seed, code)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    print("Both factors replaced. Wait for the next code before verifying.")
    check = getpass.getpass("Re-enter your new password: ")
    fresh = getpass.getpass("Next six-digit code: ")
    try:
        credentials = owner.Credentials(email=row["email"], password=check, code=fresh)
        token, _ = owner.login(credentials, SimpleNamespace(client=None), "studio")
    except (ValueError, HTTPException):
        raise SystemExit("Rotation saved. Login unverified. Try Studio with a fresh code.") from None
    try:
        if not owner.resolve(token, "studio"):
            raise SystemExit("Rotation saved. Session verification failed.")
    finally:
        owner.revoke(token)
    if owner.resolve(token, "studio"):
        raise SystemExit("Session revocation failed. Keep services offline.")
    print("Password, MFA, session lookup and sign-out verified.")


if __name__ == "__main__":
    main()
