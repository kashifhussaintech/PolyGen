import pytest

from app.services import auth, foundry, tenancy


@pytest.fixture
def tenant_context(tmp_path, monkeypatch):
    database = tmp_path / "tenant.db"
    monkeypatch.setattr(auth, "DATABASE_PATH", database)
    monkeypatch.setattr(tenancy, "DATABASE_PATH", database)
    monkeypatch.setattr(foundry, "DATABASE_PATH", database)
    monkeypatch.setattr(auth, "AUTH_JWT_SECRET", "test-secret-for-polygen-auth-" + "x" * 32)

    owner = auth.register_user("owner@example.test", "Owner-password-123!", "Project Owner")["user"]
    member = auth.register_user("member@example.test", "Member-password-123!", "Project Member")["user"]
    outsider = auth.register_user("outsider@example.test", "Outsider-password-123!", "Project Outsider")["user"]
    project = foundry.create_project("Private project", "Tenant isolation test")
    other_project = foundry.create_project("Other project", "Separate tenant")
    tenancy.grant_project_role(project["id"], owner["id"], "owner")
    tenancy.grant_project_role(project["id"], member["id"], "viewer")
    tenancy.grant_project_role(other_project["id"], outsider["id"], "owner")
    return owner, member, outsider, project, other_project


def test_project_membership_isolation_and_role_levels(tenant_context):
    owner, member, outsider, project, other_project = tenant_context
    assert [item["id"] for item in tenancy.list_user_projects(owner["id"])] == [project["id"]]
    assert [item["id"] for item in tenancy.list_user_projects(member["id"])] == [project["id"]]
    assert [item["id"] for item in tenancy.list_user_projects(outsider["id"])] == [other_project["id"]]

    assert tenancy.require_project_role(project["id"], member["id"], "viewer") == "viewer"
    with pytest.raises(PermissionError):
        tenancy.require_project_role(project["id"], member["id"], "editor")
    with pytest.raises(PermissionError):
        tenancy.require_project_role(project["id"], outsider["id"], "viewer")

    tenancy.grant_project_role(project["id"], member["id"], "editor")
    assert tenancy.require_project_role(project["id"], member["id"], "editor") == "editor"


def test_project_owner_cannot_remove_the_final_owner(tenant_context):
    owner, _, _, project, _ = tenant_context
    with pytest.raises(ValueError, match="final project owner"):
        tenancy.remove_project_member(project["id"], owner["id"])
    assert tenancy.get_project_role(project["id"], owner["id"]) == "owner"


def test_project_owner_cannot_demote_the_final_owner(tenant_context):
    owner, member, _, project, _ = tenant_context
    with pytest.raises(ValueError, match="final project owner"):
        tenancy.grant_project_role(project["id"], owner["id"], "admin")
    assert tenancy.get_project_role(project["id"], owner["id"]) == "owner"

    tenancy.grant_project_role(project["id"], member["id"], "owner")
    assert tenancy.get_project_role(project["id"], member["id"]) == "owner"
    assert tenancy.grant_project_role(project["id"], owner["id"], "admin")["role"] == "admin"


def test_refresh_tokens_are_rotated_and_single_use(monkeypatch, tmp_path):
    monkeypatch.setattr(auth, "DATABASE_PATH", tmp_path / "refresh.db")
    monkeypatch.setattr(auth, "AUTH_JWT_SECRET", "test-secret-for-polygen-auth-" + "x" * 32)
    tokens = auth.register_user("refresh@example.test", "Refresh-password-123!", "Refresh Tester")
    user_id = auth.decode_access_token(tokens["access_token"])

    rotated = auth.refresh_tokens(tokens["refresh_token"])
    assert auth.decode_access_token(rotated["access_token"]) == user_id
    with pytest.raises(PermissionError, match="invalid or expired"):
        auth.refresh_tokens(tokens["refresh_token"])

    assert auth.revoke_refresh_token(rotated["refresh_token"]) is True
    with pytest.raises(PermissionError):
        auth.refresh_tokens(rotated["refresh_token"])


def test_login_uses_normalized_email_and_verifies_password(monkeypatch, tmp_path):
    monkeypatch.setattr(auth, "DATABASE_PATH", tmp_path / "login.db")
    monkeypatch.setattr(auth, "AUTH_JWT_SECRET", "test-secret-for-polygen-auth-" + "x" * 32)
    auth.register_user("CaseSensitive@example.test", "Valid-password-123!", "Login Tester")
    tokens = auth.login_user("CASESENSITIVE@example.test", "Valid-password-123!")
    assert tokens["user"]["email"] == "casesensitive@example.test"
    with pytest.raises(PermissionError, match="Invalid email or password"):
        auth.login_user("casesensitive@example.test", "incorrect-password")



def test_missing_dataset_and_run_resources_return_not_found(tmp_path, monkeypatch):
    from app.services import foundry_datasets, foundry_runs

    database = tmp_path / "missing-resources.db"
    for service in (auth, foundry, tenancy, foundry_datasets, foundry_runs):
        monkeypatch.setattr(service, "DATABASE_PATH", database)
    monkeypatch.setattr(auth, "AUTH_JWT_SECRET", "test-secret-for-polygen-auth-" + "x" * 32)

    tokens = auth.register_user(
        "resource-lookup@example.test",
        "PolyGen-test-password-123!",
        "Resource Lookup",
    )
    project = foundry.create_project("Resource lookup project")
    tenancy.grant_project_role(project["id"], tokens["user"]["id"], "owner")

    with pytest.raises(LookupError, match="dataset"):
        tenancy.require_dataset_role("missing-dataset", tokens["user"]["id"], "viewer")
    with pytest.raises(LookupError, match="experiment run"):
        tenancy.require_run_role("missing-run", tokens["user"]["id"], "viewer")



def test_refresh_token_revocation_is_bound_to_authenticated_user(tmp_path, monkeypatch):
    database = tmp_path / "refresh-owner.db"
    monkeypatch.setattr(auth, "DATABASE_PATH", database)
    monkeypatch.setattr(auth, "AUTH_JWT_SECRET", "test-secret-for-polygen-auth-" + "x" * 32)
    owner_tokens = auth.register_user(
        "refresh-owner@example.test", "Owner-password-123!", "Refresh Owner"
    )
    other_tokens = auth.register_user(
        "refresh-other@example.test", "Other-password-123!", "Other User"
    )

    assert auth.revoke_refresh_token_for_user(
        owner_tokens["refresh_token"], other_tokens["user"]["id"]
    ) is False
    # A wrong-account logout attempt must not invalidate the owner's session.
    rotated = auth.refresh_tokens(owner_tokens["refresh_token"])
    assert rotated["user"]["id"] == owner_tokens["user"]["id"]

    assert auth.revoke_refresh_token_for_user(
        rotated["refresh_token"], owner_tokens["user"]["id"]
    ) is True
    with pytest.raises(PermissionError, match="invalid or expired"):
        auth.refresh_tokens(rotated["refresh_token"])



def test_disabled_account_cannot_rotate_refresh_session(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "DATABASE_PATH", tmp_path / "disabled-account.db")
    monkeypatch.setattr(auth, "AUTH_JWT_SECRET", "test-secret-for-polygen-auth-" + "x" * 32)
    tokens = auth.register_user(
        "disabled@example.test", "Disabled-password-123!", "Disabled User"
    )
    with auth._connection() as con:
        con.execute(
            "UPDATE auth_users SET status='disabled' WHERE id=?",
            (tokens["user"]["id"],),
        )
    with pytest.raises(PermissionError, match="invalid or expired"):
        auth.refresh_tokens(tokens["refresh_token"])


def test_owned_project_rolls_back_if_membership_insert_fails(tenant_context):
    import sqlite3

    owner, _, _, _, _ = tenant_context
    with tenancy._connection() as connection:
        connection.execute("""
            CREATE TRIGGER reject_membership BEFORE INSERT ON foundry_project_members
            BEGIN
                SELECT RAISE(ABORT, 'membership insert failed');
            END
        """)

    with pytest.raises(sqlite3.IntegrityError, match="membership insert failed"):
        tenancy.create_owned_project(owner["id"], "Incomplete workspace")

    assert all(project["name"] != "Incomplete workspace" for project in foundry.list_projects())
