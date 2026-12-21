import json
import logging
import sys
import time
from contextvars import ContextVar
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from starlette.datastructures import MutableHeaders
from starlette.middleware.base import BaseHTTPMiddleware
from app.api.routes import router
from app.api.auth_routes import router as auth_router
from app.api.tenancy_routes import router as tenancy_router
from app.api.automation_routes import router as automation_router
from app.core.config import CORS_ORIGINS, DATABASE_PATH, STORAGE_DIR
from app.operations import ready

# Request size limit (10 MB for JSON, 11 MB for multipart with image)
MAX_REQUEST_SIZE = 11 * 1024 * 1024
# Request timeout (seconds)
REQUEST_TIMEOUT_SECONDS = 60

# Validate CORS origins: reject wildcard in production
if "*" in CORS_ORIGINS:
    raise RuntimeError("CORS_ORIGINS must not contain wildcard '*'. Set explicit origins via POLYGEN_CORS_ORIGINS.")

# Structured JSON logging
class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        log_obj = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if hasattr(record, "request_id"):
            log_obj["request_id"] = record.request_id
        if hasattr(record, "path"):
            log_obj["path"] = record.path
        if hasattr(record, "method"):
            log_obj["method"] = record.method
        if hasattr(record, "status_code"):
            log_obj["status_code"] = record.status_code
        if hasattr(record, "duration_ms"):
            log_obj["duration_ms"] = record.duration_ms
        if record.exc_info:
            log_obj["exception"] = self.formatException(record.exc_info)
        return json.dumps(log_obj)

# Configure root logger with JSON formatter
handler = logging.StreamHandler(sys.stdout)
handler.setFormatter(JsonFormatter())
root_logger = logging.getLogger()
root_logger.handlers = [handler]
root_logger.setLevel(logging.INFO)

# Request ID context variable
request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, title="PolyGen API", version="0.1.0", description="Generative text-to-3D asset pipeline")

# Paths exempt from request timeout (long downloads/uploads)
# Asset downloads: /api/assets/{asset_id}/download
# Worker dataset downloads: /api/foundry/workers/runs/{run_id}/dataset
# Worker context (includes dataset): /api/foundry/workers/runs/{run_id}/context
# Worker artifact upload: /api/foundry/workers/runs/{run_id}/artifacts/{artifact_id}/content
TIMEOUT_EXEMPT_PATHS = {
    "/api/assets/",              # covers /api/assets/{asset_id}/download
    "/api/foundry/workers/runs/", # covers /dataset, /context, /artifacts/*/content
}

def _is_timeout_exempt(path: str) -> bool:
    return any(path.startswith(p) for p in TIMEOUT_EXEMPT_PATHS)

# Request size limit middleware
class RequestSizeLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > MAX_REQUEST_SIZE:
                    return JSONResponse(status_code=413, content={"detail": "Request body too large"})
            except ValueError:
                return JSONResponse(status_code=400, content={"detail": "Invalid Content-Length"})
        # Chunked bodies (no Content-Length): not limited by this middleware; downstream
        # handlers (e.g., multipart) enforce their own limits.
        return await call_next(request)

# Request timeout middleware
class RequestTimeoutMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        import asyncio
        if _is_timeout_exempt(request.url.path):
            return await call_next(request)
        try:
            return await asyncio.wait_for(call_next(request), timeout=REQUEST_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            return JSONResponse(status_code=504, content={"detail": "Request timeout"})

app.add_middleware(RequestSizeLimitMiddleware)
app.add_middleware(RequestTimeoutMiddleware)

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


# Request logging middleware with structured JSON
@app.middleware("http")
async def log_requests(request: Request, call_next):
    import uuid
    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4())[:8])
    request_id_var.set(request_id)
    start_time = time.perf_counter()
    logger = logging.getLogger("polygen.request")
    try:
        response = await call_next(request)
        duration_ms = int((time.perf_counter() - start_time) * 1000)
        extra = {
            "request_id": request_id,
            "path": request.url.path,
            "method": request.method,
            "status_code": response.status_code,
            "duration_ms": duration_ms,
        }
        logger.info("request completed", extra=extra)
        response.headers["X-Request-ID"] = request_id
        return response
    except Exception as e:
        duration_ms = int((time.perf_counter() - start_time) * 1000)
        extra = {
            "request_id": request_id,
            "path": request.url.path,
            "method": request.method,
            "status_code": 500,
            "duration_ms": duration_ms,
        }
        logger.exception("request failed", extra=extra)
        raise


# Friendly validation error for login endpoint
@app.exception_handler(RequestValidationError)
async def private_validation(request, exc):
    if request.url.path.rstrip("/") == "/api/auth/login":
        return JSONResponse({"detail": "Invalid sign-in fields."}, status_code=422)
    return await request_validation_exception_handler(request, exc)


@app.get("/api/ready")
def readiness():
    available = ready(DATABASE_PATH, STORAGE_DIR)
    return JSONResponse(
        {"status": "ready" if available else "unavailable"},
        status_code=200 if available else 503,
        headers={"Cache-Control": "no-store"},
    )


@app.get("/")
def root():
    return {"name": "PolyGen API", "docs": "/docs", "health": "/api/health"}