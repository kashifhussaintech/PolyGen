from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.datastructures import MutableHeaders
from app.api.routes import router
from app.api.auth_routes import router as auth_router
from app.api.tenancy_routes import router as tenancy_router
from app.api.automation_routes import router as automation_router
from app.core.config import CORS_ORIGINS

app = FastAPI(title="PolyGen API", version="0.1.0", description="Generative text-to-3D asset pipeline")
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

def response_headers(app):
    async def middleware(scope, receive, send):
        async def send_response(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.setdefault("X-Content-Type-Options", "nosniff")
                headers.setdefault("Referrer-Policy", "no-referrer")
                if scope["path"].startswith("/api/"):
                    headers.setdefault("Cache-Control", "no-store")
            await send(message)

        await app(scope, receive, send_response)

    return middleware


app.add_middleware(response_headers)


@app.get("/")
def root():
    return {"name": "PolyGen API", "docs": "/docs", "health": "/api/health"}
