"""Create a local-only demo/reviewer account and seed sample GLB assets."""
import os
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import owner
from app.services import assets as assets_service
from app.services import auth
from app.services import jobs as jobs_service
from app.services import storage as storage_service


def main():
    if os.getenv("POLYGEN_DEMO_AUTH", "").strip().lower() != "true":
        raise SystemExit("Enable demo access only in an isolated test environment.")
    email = os.environ["DEMO_USER_EMAIL"].strip().lower()
    password = os.environ["DEMO_USER_PASSWORD"]
    if not auth.EMAIL_RE.fullmatch(email) or not 16 <= len(password) <= 256:
        raise SystemExit("Provide a valid demo email and a 16-256 character password.")

    with auth._connection() as db:
        owner.schema(db)
        existing = db.execute("SELECT id FROM auth_users WHERE lower(email)=?", (email,)).fetchone()
        if existing:
            raise SystemExit("Account already exists. No changes made.")
        else:
            uid = str(uuid.uuid4())
            db.execute(
                """INSERT INTO auth_users(id,email,display_name,password_hash,status,created_at,updated_at)
                   VALUES(?,?,?,?,'active',datetime('now'),datetime('now'))""",
                (uid, email, "Infotact Reviewer", auth._password_hash(password)),
            )
        db.execute("INSERT OR IGNORE INTO pg_demo_users(user_id) VALUES(?)", (uid,))

    existing_assets = assets_service.list_assets(user_id=uid)
    if not existing_assets:
        samples = [
            ("Stylized Red Ceramic Mug", Path("storage/assets/0371905e-fff3-4102-a4c4-ad1d653877aa.glb")),
            ("Minimalist Accent Chair", Path("storage/assets/daffa932-91c6-4f23-bfc5-c2b860e34c73.glb")),
        ]
        for label, src in samples:
            if not src.is_file():
                continue
            saved = storage_service.save_generated_file(str(src), label, user_id=uid)
            assets_service.save_asset(saved)
            job = jobs_service.create_job(label, "huggingface_space", user_id=uid)
            jobs_service.update_job(
                job["id"],
                status="succeeded",
                message="Sample verified GLB pre-loaded for review.",
                asset_id=saved["id"],
            )
            print(f"Seeded sample asset: {label} ({saved['id']})")
    else:
        print(f"Demo account already has {len(existing_assets)} asset(s).")

    print("Demo account created.")


if __name__ == "__main__":
    main()
