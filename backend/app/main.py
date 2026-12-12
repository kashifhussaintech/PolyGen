from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from starlette.datastructures import MutableHeaders
from app.api.routes import router
from app.api.auth_routes import router as auth_router
from app.api.tenancy_routes import router as tenancy_router
from app.api.automation_routes import router as automation_router
from app.core.config import CORS_ORIGINS

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, title="PolyGen API", version="0.1.0", description="Generative text-to-3D asset pipeline")
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-PolyGen-Worker-Token", "X-PolyGen-Lease-Token"],
)
app.include_router(router, prefix="/api")
app.include_router(auth_router, prefix="/api")
app.include_router(tenancy_router, prefix="/api")
app.include_router(automation_router, prefix="/api")

# Security headers middleware: nosniff, referrer-policy, X-Frame-Options on all; no-store only on /api/*
def response_headers(app):
    async def middleware(scope, receive, send):
        async def send_response(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.setdefault("X-Content-Type-Options", "nosniff")
                headers.setdefault("Referrer-Policy", "no-referrer")
                headers.setdefault("X-Frame-Options", "DENY")
                if scope["path"].startswith("/api/"):
                    headers.setdefault("Cache-Control", "no-store")
            await send(message)

        await app(scope, receive, send_response)

    return middleware


app.add_middleware(response_headers)


# Friendly validation error for login endpoint
@app.exception_handler(RequestValidationError)
async def private_validation(request, exc):
    if request.url.path.rstrip("/") == "/api/auth/login":
        return JSONResponse({"detail": "Invalid sign-in fields."}, status_code=422)
    return await request_validation_exception_handler(request, exc)


@app.get("/")
def root():
    return {"name": "PolyGen API", "docs": "/docs", "health": "/api/health"}