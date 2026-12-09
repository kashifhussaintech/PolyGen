from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.routes import router
from app.core.config import CORS_ORIGINS

app = FastAPI(title="PolyGen API", version="0.1.0", description="Generative text-to-3D asset pipeline")
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Content-Type"],
)
app.include_router(router, prefix="/api")

@app.get("/")
def root():
    return {"name": "PolyGen API", "docs": "/docs", "health": "/api/health"}
