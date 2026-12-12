from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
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

@app.middleware("http")
async def private_headers(request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.exception_handler(RequestValidationError)
async def private_validation(request, exc):
    if request.url.path.rstrip("/") == "/api/auth/login":
        return JSONResponse({"detail": "Invalid sign-in fields."}, status_code=422)
    # Pydantic validation errors include the submitted input by default.  Avoid
    # reflecting credentials, private prompts, or other user data into logs
    # and clients while retaining field locations and useful error messages.
    errors = [{key: value for key, value in error.items() if key not in {"input", "ctx"}}
              for error in exc.errors()]
    return JSONResponse({"detail": jsonable_encoder(errors)}, status_code=422)
