from pydantic import BaseModel
from typing import Optional, List

class AlertCreate(BaseModel):
    type: str  # violence, distress, combined
    source: str
    video_score: float
    audio_score: float
    combined_score: float
    detected_classes: List[str]
    severity: str  # CRITICAL, HIGH, WARNING, NORMAL
    notes: Optional[str] = None
    thumbnail_base64: Optional[str] = None

class AlertResponse(AlertCreate):
    id: str
    timestamp: str
    resolved: bool = False

class AlertStatusUpdate(BaseModel):
    resolved: bool
    notes: Optional[str] = None
