"""User registration, sign-in, token refresh and sign-out endpoints."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.core.security import get_current_user
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["Authentication"])


class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=320)
    password: str = Field(min_length=12, max_length=256)
    display_name: str = Field(min_length=1, max_length=120)


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=320)
    password: str = Field(min_length=1, max_length=256)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=32, max_length=256)


def _client_ip(request: Request) -> str:
    # Use the socket peer address. Do not trust X-Forwarded-For unless a known
    # reverse proxy is configured to overwrite it.
    return request.client.host if request.client else "unknown"


@router.post("/register", status_code=201)
def register(payload: RegisterRequest, request: Request):
    try:
        auth_service.consume_rate_limit("register:" + _client_ip(request), max_attempts=5, window_seconds=3600)
        return auth_service.register_user(payload.email, payload.password, payload.display_name)
    except PermissionError as exc:
        raise HTTPException(status_code=429, detail=str(exc), headers={"Retry-After": "3600"}) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409 if "already exists" in str(exc) else 422, detail=str(exc)) from exc


@router.post("/login")
def login(payload: LoginRequest, request: Request):
    identity = "login:" + _client_ip(request) + ":" + payload.email.strip().lower()
    try:
        auth_service.check_rate_limit(identity)
    except PermissionError as exc:
        raise HTTPException(status_code=429, detail=str(exc), headers={"Retry-After": "900"}) from exc
    try:
        tokens = auth_service.login_user(payload.email, payload.password)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except PermissionError as exc:
        try:
            auth_service.record_rate_limit_failure(identity, max_attempts=10, window_seconds=900, block_seconds=900)
        except PermissionError as blocked:
            raise HTTPException(status_code=429, detail=str(blocked), headers={"Retry-After": "900"}) from blocked
        raise HTTPException(status_code=401, detail=str(exc), headers={"WWW-Authenticate": "Bearer"}) from exc
    auth_service.clear_rate_limit(identity)
    return tokens


@router.post("/refresh")
def refresh(payload: RefreshRequest):
    try:
        return auth_service.refresh_tokens(payload.refresh_token)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


@router.get("/me")
def me(user=Depends(get_current_user)):
    return user


@router.post("/logout")
def logout(payload: RefreshRequest, user=Depends(get_current_user)):
    return {
        "revoked": auth_service.revoke_refresh_token_for_user(
            payload.refresh_token, user["id"]
        )
    }
