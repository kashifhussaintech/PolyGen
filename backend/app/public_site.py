"""Private website. Only login, minimal liveness and signed Stripe events bypass the cookie."""
import base64
import hashlib
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from app import owner
from app.api.site import router

root = Path(__file__).resolve().parents[2] / "site" / "dist"
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(router, prefix="/api")
PREVIEW = os.getenv("POLYGEN_LOCAL_PREVIEW") == "1"
COOKIE = "pg-preview" if PREVIEW else "__Host-polygen"
LOGIN = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>PolyGen | Owner sign-in</title>
<style>body{margin:0;display:grid;place-items:center;min-height:100vh;color:#eeedff;
background:#0c0d18;font:16px/1.5 system-ui}form{padding:24px;width:min(82vw,350px)}
small{color:#79ecd1;letter-spacing:.15em}input,button{width:100%;box-sizing:border-box;
padding:12px;margin:5px 0 20px;border:1px solid #535173;border-radius:8px;color:inherit;
background:#18192e;font:inherit}button{background:#79ecd1;color:#0c0d18;font-weight:700;cursor:pointer}</style>
<form method="post" action="/owner/login"><small>POLYGEN / PRIVATE</small><h1>Owner sign-in</h1>
<label>Email<input name="email" autocomplete="username" type="email" required></label>
<label>Password<input name="password" autocomplete="current-password" type="password" required></label>
<label>Authenticator code<input name="code" inputmode="numeric" autocomplete="one-time-code"
pattern="[0-9]{6}" required></label><button>Sign in</button></form></html>"""


def _style_hash():
    css = LOGIN.split("<style>", 1)[1].split("</style>", 1)[0]
    return base64.b64encode(hashlib.sha256(css.encode()).digest()).decode("ascii")


LOGIN_STYLE_HASH = _style_hash()


def _foreign_request(request: Request) -> bool:
    # Browser form posts may carry Origin without Fetch Metadata.
    if request.headers.get("sec-fetch-site") in ("cross-site", "same-site"):
        return True
    origins = request.headers.getlist("origin")
    if not origins:
        return False  # Non-browser clients, including signed webhooks.
    expected = os.getenv("SITE_ORIGIN", "").rstrip("/")
    if PREVIEW or not expected:
        expected = str(request.base_url).rstrip("/")
    return origins != [expected]


@app.middleware("http")
async def protect(request: Request, call_next):
    path, method = request.url.path, request.method
    response = None
    if method == "POST":
        length = request.headers.get("content-length", "")
        if not length.isdecimal() or len(length) > 8 or int(length) > 65536:
            response = JSONResponse({"detail": "Invalid body size"}, status_code=413)
        elif _foreign_request(request):
            response = JSONResponse({"detail": "Cross-origin request refused"}, status_code=403)
    allowed = (method, path) in {
        ("GET","/healthz"), ("GET","/owner/login"), ("POST","/owner/login"),
        ("GET","/robots.txt"), ("POST","/api/site/stripe")}
    if response is None and not allowed:
        user = await run_in_threadpool(owner.resolve, request.cookies.get(COOKIE), "web")
        if not user:
            if method == "GET" and not path.startswith("/api/"):
                response = RedirectResponse("/owner/login", status_code=303)
            else:
                response = JSONResponse({"detail":"Owner session required"}, status_code=401)
    if response is None:
        response = await call_next(request)
        if response.status_code == 404 and not path.startswith("/api/"):
            response = HTMLResponse((root / "404.html").read_text(encoding="utf8"), status_code=404)
    style = f" 'sha256-{LOGIN_STYLE_HASH}'" if path == "/owner/login" else ""
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; object-src 'none'; frame-ancestors 'none'; "
        "base-uri 'none'; form-action 'self'; connect-src 'self'; style-src 'self'" + style)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    response.headers["Referrer-Policy"] = "same-origin" if path == "/owner/login" else "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    return response


@app.get("/owner/login")
def login_form():
    return HTMLResponse(LOGIN)


@app.post("/owner/login")
async def sign_in(request: Request):
    try:
        form = await request.form(max_files=0, max_fields=3)
        credentials = owner.Credentials.model_validate(dict(form))
        token, _ = await run_in_threadpool(owner.login, credentials, request, "web")
    except (ValidationError, HTTPException) as exc:
        limited = getattr(exc, "status_code", 0) == 429
        msg = "Too many attempts. Try again later." if limited else "Sign-in failed. Check your password and use a fresh code."
        return HTMLResponse(LOGIN.replace("<label>Email", '<p role="alert">'+msg+'</p><label>Email',1),
                            status_code=429 if limited else 401)
    response = RedirectResponse("/", status_code=303)
    response.set_cookie(COOKIE, token, httponly=True, secure=not PREVIEW,
                        samesite="strict", max_age=owner.TTL, path="/")
    return response


@app.post("/owner/logout")
def sign_out(request: Request):
    owner.revoke(request.cookies[COOKIE])
    response = RedirectResponse("/owner/login", status_code=303)
    response.delete_cookie(COOKIE, secure=not PREVIEW, httponly=True, samesite="strict", path="/")
    return response


@app.get("/robots.txt")
def robots():
    return PlainTextResponse("User-agent: *\nDisallow: /\n")


@app.get("/healthz")
def health():
    return {"status": "ok", "preview": PREVIEW}


app.mount("/", StaticFiles(directory=root, html=True, check_dir=False))
