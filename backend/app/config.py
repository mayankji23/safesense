import os
import logging
import secrets
from pydantic_settings import BaseSettings

logger = logging.getLogger(__name__)

class Settings(BaseSettings):
    PROJECT_NAME: str = "SafeSense — AI Violence & Distress Detection System"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api"
    # NEVER ship a hardcoded production secret. Provide SECRET_KEY via env;
    # if missing, an ephemeral random key is generated (tokens won't survive
    # restarts) and a loud warning is logged.
    SECRET_KEY: str = os.getenv("SECRET_KEY", "")
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 days
    
    # Database
    MONGODB_URL: str = os.getenv("MONGODB_URL", "mongodb://localhost:27017")
    DATABASE_NAME: str = "safesense_db"

    # CORS: comma-separated explicit origins (credentials require explicit
    # origins — "*" is invalid with allow_credentials=True)
    CORS_ORIGINS: str = os.getenv(
        "CORS_ORIGINS", "http://localhost:8000,http://127.0.0.1:8000"
    )
    
    # Model Thresholds
    DEFAULT_VIDEO_WEIGHT: float = 0.6
    DEFAULT_AUDIO_WEIGHT: float = 0.4
    ALERT_THRESHOLD: float = 0.70
    WARNING_THRESHOLD: float = 0.45
    
    class Config:
        case_sensitive = True

settings = Settings()

if not settings.SECRET_KEY:
    settings.SECRET_KEY = secrets.token_hex(32)
    logger.warning(
        "⚠️ SECRET_KEY env var not set — generated an ephemeral key. "
        "Login tokens will be invalidated on restart. "
        "Set SECRET_KEY in your environment for production."
    )
