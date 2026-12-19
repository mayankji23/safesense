import datetime
import uuid
import logging
from typing import List, Dict, Any
from app.database import db_manager, in_memory_db
from app.models.alert import AlertCreate, AlertResponse

logger = logging.getLogger(__name__)

class AlertService:
    def __init__(self):
        self.active_websockets = []

    def register_websocket(self, websocket):
        self.active_websockets.append(websocket)

    def unregister_websocket(self, websocket):
        if websocket in self.active_websockets:
            self.active_websockets.remove(websocket)

    async def in_memory_broadcast(self, data: dict):
        disconnected = []
        for ws in self.active_websockets:
            try:
                await ws.send_json(data)
            except Exception:
                disconnected.append(ws)
        for ws in disconnected:
            self.unregister_websocket(ws)

    async def create_alert(self, alert_data: AlertCreate) -> AlertResponse:
        alert_id = f"alt_{uuid.uuid4().hex[:8]}"
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()

        alert_dict = {
            "id": alert_id,
            "type": alert_data.type,
            "source": alert_data.source,
            "video_score": alert_data.video_score,
            "audio_score": alert_data.audio_score,
            "combined_score": alert_data.combined_score,
            "detected_classes": alert_data.detected_classes,
            "severity": alert_data.severity,
            "notes": alert_data.notes or "Automated real-time AI alert generated.",
            "thumbnail_base64": alert_data.thumbnail_base64,
            "timestamp": now_iso,
            "resolved": False
        }

        if db_manager.use_memory_fallback:
            in_memory_db["alerts"].insert(0, alert_dict)
        else:
            await db_manager.db.alerts.insert_one(alert_dict)

        # Broadcast real-time alert to all connected dashboard frontends
        await self.in_memory_broadcast({
            "event": "NEW_ALERT",
            "alert": alert_dict
        })

        logger.info(f"Generated {alert_dict['severity']} Alert [{alert_id}]: {alert_dict['detected_classes']}")
        return AlertResponse(**alert_dict)

    async def get_alerts(self, limit: int = 50) -> List[Dict[str, Any]]:
        if db_manager.use_memory_fallback:
            return in_memory_db["alerts"][:limit]
        else:
            cursor = db_manager.db.alerts.find().sort("timestamp", -1).limit(limit)
            alerts = await cursor.to_list(length=limit)
            for a in alerts:
                a["id"] = str(a.get("_id", a.get("id")))
                a.pop("_id", None)
            return alerts

    async def update_alert_status(self, alert_id: str, resolved: bool, notes: str = None) -> bool:
        if db_manager.use_memory_fallback:
            for alt in in_memory_db["alerts"]:
                if alt["id"] == alert_id:
                    alt["resolved"] = resolved
                    if notes:
                        alt["notes"] = notes
                    return True
            return False
        else:
            update_data = {"resolved": resolved}
            if notes:
                update_data["notes"] = notes
            res = await db_manager.db.alerts.update_one({"id": alert_id}, {"$set": update_data})
            return res.modified_count > 0

alert_service = AlertService()
