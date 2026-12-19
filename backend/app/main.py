from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import os
import logging

from app.config import settings
from app.database import db_manager
from app.routes import auth, alerts, analytics, upload, stream, safety

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Multimodal Audio & Video Violence and Distress Detection API & Real-Time WebSocket Server"
)

# Configure CORS — explicit origins only (required for allow_credentials).
# Override with CORS_ORIGINS env var (comma-separated) in production.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Database startup & shutdown hooks
@app.on_event("startup")
async def startup_db_client():
    await db_manager.connect()

# Include Routers
app.include_router(auth.router, prefix=settings.API_V1_STR)
app.include_router(alerts.router, prefix=settings.API_V1_STR)
app.include_router(analytics.router, prefix=settings.API_V1_STR)
app.include_router(upload.router, prefix=settings.API_V1_STR)
app.include_router(stream.router)
app.include_router(safety.router, prefix=settings.API_V1_STR)

# Mount Frontend static files directory if available
frontend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "frontend"))
if os.path.exists(frontend_dir):
    app.mount("/app", StaticFiles(directory=frontend_dir, html=True), name="frontend")

@app.get("/")
async def root():
    return {
        "status": "online",
        "project": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "docs_url": "/docs",
        "web_dashboard": "/app/index.html"
    }

@app.get("/health")
async def health_check():
    from app.services.video_detector import video_detector
    from app.services.audio_detector import audio_detector
    return {
        "status": "healthy",
        "database": "In-Memory DB (Fallback Active)" if db_manager.use_memory_fallback else "MongoDB Atlas (Connected)",
        # Honest per-model state: models load lazily on first request,
        # so they report "pending" until actually initialized.
        "models": {
            "video_detector": video_detector.status,
            "audio_detector": audio_detector.status,
            "fusion_engine": "active",
        },
    }
