"""FastAPI bearer-token dependencies for PolyGen."""
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app import owner
from app.services import tenancy

_bearer = HTTPBearer(auto_error=False)


def get_current_user(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer)):
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Authentication required", headers={"WWW-Authenticate": "Bearer"})
    user = owner.resolve(credentials.credentials, "studio")
    if not user:
        raise HTTPException(status_code=401, detail="Owner session required", headers={"WWW-Authenticate": "Bearer"})
    return user


def require_project_access(project_id, user, minimum="viewer"):
    try:
        return tenancy.require_project_role(project_id, user["id"], minimum)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


def require_model_access(model_id, user, minimum="viewer"):
    try:
        return tenancy.require_model_role(model_id, user["id"], minimum)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


def require_dataset_access(dataset_id, user, minimum="viewer"):
    try:
        return tenancy.require_dataset_role(dataset_id, user["id"], minimum)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


def require_run_access(run_id, user, minimum="viewer"):
    try:
        return tenancy.require_run_role(run_id, user["id"], minimum)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
