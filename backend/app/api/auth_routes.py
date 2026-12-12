"""Owner-only API authentication. Enrollment is local to the server."""
from fastapi import APIRouter, Depends, Request
from app import owner
from app.core.security import get_current_user

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/login")
def login(payload: owner.Credentials, request: Request):
    token, user = owner.login(payload, request, "studio")
    return {"access_token": token, "user": user, "expires_in": owner.TTL}


@router.get("/me")
def me(user=Depends(get_current_user)):
    return user


@router.post("/logout")
def logout(request: Request, user=Depends(get_current_user)):
    owner.revoke(request.headers["authorization"].split(" ", 1)[1])
    return {"revoked": True}
