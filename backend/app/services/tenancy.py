"""Project membership and role-based access control."""
from app.core.sqlite import connect_database
from app.core.config import DATABASE_PATH
from app.services import foundry as foundry_service
from datetime import datetime, timezone
from contextlib import contextmanager

ROLE_LEVEL = {"viewer": 10, "editor": 20, "admin": 30, "owner": 40}
VALID_ROLES = set(ROLE_LEVEL)


def _connect():
    # Ensure the project table exists before any membership query.
    project_con = foundry_service._connect()
    project_con.close()
    con = connect_database(DATABASE_PATH)
    con.execute("""
        CREATE TABLE IF NOT EXISTS foundry_project_members (
            project_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('owner','admin','editor','viewer')),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY(project_id, user_id)
        )
    """)
    con.execute("CREATE INDEX IF NOT EXISTS idx_project_members_user ON foundry_project_members(user_id, project_id)")
    return con


@contextmanager
def _connection():
    con = _connect()
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def create_owned_project(user_id, name, description=""):
    """Persist a workspace and its first owner in one transaction."""
    with _connection() as con:
        con.execute("BEGIN IMMEDIATE")
        user = con.execute("SELECT id FROM auth_users WHERE id=? AND status='active'", (user_id,)).fetchone()
        if user is None:
            raise LookupError("Active user account not found")
        project = foundry_service.insert_project(con, name, description)
        con.execute(
            "INSERT INTO foundry_project_members(project_id,user_id,role,created_at,updated_at) VALUES(?,?,?,?,?)",
            (project["id"], user_id, "owner", project["created_at"], project["updated_at"]),
        )
        return project


def grant_project_role(project_id, user_id, role="viewer"):
    if role not in VALID_ROLES:
        raise ValueError("Unsupported project role")
    with _connection() as con:
        con.execute("BEGIN IMMEDIATE")
        project = con.execute("SELECT id FROM foundry_projects WHERE id=?", (project_id,)).fetchone()
        user = con.execute("SELECT id FROM auth_users WHERE id=? AND status='active'", (user_id,)).fetchone()
        if project is None:
            raise LookupError("Foundry project not found")
        if user is None:
            raise LookupError("Active user account not found")
        existing = con.execute(
            "SELECT role FROM foundry_project_members WHERE project_id=? AND user_id=?",
            (project_id, user_id),
        ).fetchone()
        if existing is not None and existing["role"] == "owner" and role != "owner":
            owner_count = con.execute(
                "SELECT COUNT(*) AS count FROM foundry_project_members WHERE project_id=? AND role='owner'",
                (project_id,),
            ).fetchone()["count"]
            if owner_count <= 1:
                raise ValueError("The final project owner cannot be demoted")
        now = datetime.now(timezone.utc).isoformat()
        con.execute("""
            INSERT INTO foundry_project_members(project_id,user_id,role,created_at,updated_at)
            VALUES(?,?,?,?,?)
            ON CONFLICT(project_id,user_id) DO UPDATE SET role=excluded.role, updated_at=excluded.updated_at
        """, (project_id, user_id, role, now, now))
    return get_project_member(project_id, user_id)


def get_project_role(project_id, user_id):
    with _connection() as con:
        row = con.execute(
            "SELECT role FROM foundry_project_members WHERE project_id=? AND user_id=?",
            (project_id, user_id),
        ).fetchone()
    return row["role"] if row else None


def require_project_role(project_id, user_id, minimum="viewer"):
    if minimum not in ROLE_LEVEL:
        raise ValueError("Unsupported minimum role")
    if foundry_service.get_project(project_id) is None:
        raise LookupError("Foundry project not found")
    actual = get_project_role(project_id, user_id)
    if actual is None or ROLE_LEVEL[actual] < ROLE_LEVEL[minimum]:
        raise PermissionError("You do not have permission to access this project")
    return actual


def require_model_role(model_id, user_id, minimum="viewer"):
    with _connection() as con:
        row = con.execute("SELECT project_id FROM foundry_models WHERE id=?", (model_id,)).fetchone()
    if row is None or not row["project_id"]:
        raise LookupError("Foundry model not found")
    require_project_role(row["project_id"], user_id, minimum)
    return row["project_id"]


def require_dataset_role(dataset_id, user_id, minimum="viewer"):
    # Initialize the owning service schema first so a lookup on a fresh database
    # returns a normal not-found result instead of a missing-table error.
    from app.services import foundry_datasets

    bootstrap = foundry_datasets._connect()
    bootstrap.close()
    with _connection() as con:
        row = con.execute("SELECT project_id FROM foundry_datasets WHERE id=?", (dataset_id,)).fetchone()
    if row is None:
        raise LookupError("Foundry dataset not found")
    require_project_role(row["project_id"], user_id, minimum)
    return row["project_id"]


def require_run_role(run_id, user_id, minimum="viewer"):
    from app.services import foundry_runs

    bootstrap = foundry_runs._connect()
    bootstrap.close()
    with _connection() as con:
        row = con.execute("SELECT project_id FROM foundry_experiment_runs WHERE id=?", (run_id,)).fetchone()
    if row is None:
        raise LookupError("Foundry experiment run not found")
    require_project_role(row["project_id"], user_id, minimum)
    return row["project_id"]


def list_user_projects(user_id):
    with _connection() as con:
        rows = con.execute("""
            SELECT p.*, m.role AS current_user_role
            FROM foundry_projects p
            JOIN foundry_project_members m ON m.project_id=p.id
            WHERE m.user_id=?
            ORDER BY p.updated_at DESC LIMIT 200
        """, (user_id,)).fetchall()
    return [dict(row) for row in rows]


def get_project_member(project_id, user_id):
    with _connection() as con:
        row = con.execute("""
            SELECT u.id AS user_id, u.email, u.display_name, m.role, m.created_at
            FROM foundry_project_members m
            JOIN auth_users u ON u.id=m.user_id
            WHERE m.project_id=? AND m.user_id=?
        """, (project_id, user_id)).fetchone()
    return dict(row) if row else None


def list_project_members(project_id):
    with _connection() as con:
        rows = con.execute("""
            SELECT u.id AS user_id, u.email, u.display_name, m.role, m.created_at
            FROM foundry_project_members m
            JOIN auth_users u ON u.id=m.user_id
            WHERE m.project_id=? ORDER BY
                CASE m.role WHEN 'owner' THEN 0 WHEN 'admin' THEN 1 WHEN 'editor' THEN 2 ELSE 3 END,
                u.email
        """, (project_id,)).fetchall()
    return [dict(row) for row in rows]


def remove_project_member(project_id, user_id):
    con = _connect()
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute(
            "SELECT role FROM foundry_project_members WHERE project_id=? AND user_id=?",
            (project_id, user_id),
        ).fetchone()
        if row is None:
            con.commit()
            return False
        if row["role"] == "owner":
            owners = con.execute(
                "SELECT COUNT(*) AS count FROM foundry_project_members WHERE project_id=? AND role='owner'",
                (project_id,),
            ).fetchone()["count"]
            if owners <= 1:
                raise ValueError("The final project owner cannot be removed")
        con.execute("DELETE FROM foundry_project_members WHERE project_id=? AND user_id=?", (project_id, user_id))
        con.commit()
        return True
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
