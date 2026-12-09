"""FastAPI bearer-token dependencies for PolyGen."""
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.services import auth as auth_service
from app.services import tenancy

_bearer = HTTPBearer(auto_error=False)


def get_current_user(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer)):
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Authentication required", headers={"WWW-Authenticate": "Bearer"})
    try:
        user_id = auth_service.decode_access_token(credentials.credentials)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc), headers={"WWW-Authenticate": "Bearer"}) from exc
    user = auth_service.get_user(user_id)
    if user is None or user.get("status") != "active":
        raise HTTPException(status_code=401, detail="Account is unavailable", headers={"WWW-Authenticate": "Bearer"})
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
