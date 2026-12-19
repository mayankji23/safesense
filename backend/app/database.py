import logging
import os
from typing import Dict, List, Any
import datetime

logger = logging.getLogger(__name__)

# Set ALLOW_DEMO_SEED=false to start with a completely empty database
# (no demo admin account, no sample alerts).
ALLOW_DEMO_SEED = os.getenv("ALLOW_DEMO_SEED", "true").lower() == "true"

# Memory fallback storage if MongoDB is unavailable
in_memory_db: Dict[str, List[Dict[str, Any]]] = {
    "users": [],
    "alerts": [],
    "sessions": [],
}

if ALLOW_DEMO_SEED:
    logger.warning(
        "⚠️ ALLOW_DEMO_SEED is enabled: seeding demo admin (admin@safesense.ai / admin123) "
        "and sample alerts. Disable with ALLOW_DEMO_SEED=false for real deployments."
    )
    in_memory_db["users"].append(
        {
            "id": "admin_1",
            "name": "Security Admin",
            "email": "admin@safesense.ai",
            "password_hash": "$2b$12$weAmiEnY7VWAXP1KXSHeaOsIgx1RJX/y/eycuKp3hbEH/Ppu4Y2KC", # bcrypt hash of 'admin123' (generate your own for real deployments)
            "role": "admin",
            "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat()
        }
    )
    in_memory_db["alerts"].extend([
        {
            "id": "alt_101",
            "type": "combined",
            "source": "Live Stream - Cam 01",
            "video_score": 0.88,
            "audio_score": 0.82,
            "combined_score": 0.856,
            "detected_classes": ["fight", "scream"],
            "severity": "CRITICAL",
            "timestamp": (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=12)).isoformat(),
            "resolved": False,
            "notes": "DEMO DATA — Severe physical altercation detected in main hall."
        },
        {
            "id": "alt_102",
            "type": "audio",
            "source": "Audio Node #4",
            "video_score": 0.20,
            "audio_score": 0.91,
            "combined_score": 0.780,
            "detected_classes": ["scream", "glass_breaking"],
            "severity": "HIGH",
            "timestamp": (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=2)).isoformat(),
            "resolved": True,
            "notes": "DEMO DATA — Distress sound matched scream pattern. Investigated by patrol."
        },
        {
            "id": "alt_103",
            "type": "video",
            "source": "Upload - surveillance_clip_02.mp4",
            "video_score": 0.79,
            "audio_score": 0.15,
            "combined_score": 0.534,
            "detected_classes": ["weapon_detected", "aggressive_pose"],
            "severity": "WARNING",
            "timestamp": (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=5)).isoformat(),
            "resolved": True,
            "notes": "DEMO DATA — Object matching knife detected."
        }
    ])

class DatabaseManager:
    def __init__(self):
        self.client = None
        self.db = None
        self.use_memory_fallback = True

    async def connect(self):
        try:
            from motor.motor_asyncio import AsyncIOMotorClient
            from app.config import settings
            self.client = AsyncIOMotorClient(settings.MONGODB_URL, serverSelectionTimeoutMS=2000)
            # Ping database
            await self.client.admin.command('ping')
            self.db = self.client[settings.DATABASE_NAME]
            self.use_memory_fallback = False
            logger.info("Connected to MongoDB Atlas / Local MongoDB successfully.")
        except Exception as e:
            logger.warning(f"MongoDB connection failed ({e}). Operating in High-Performance In-Memory DB Mode.")
            self.use_memory_fallback = True

db_manager = DatabaseManager()
