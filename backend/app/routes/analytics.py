from fastapi import APIRouter, Depends
from app.services.alert_service import alert_service
from app.services.video_detector import video_detector
from app.services.audio_detector import audio_detector
from app.routes.auth import get_current_user

router = APIRouter(prefix="/analytics", tags=["Analytics"])

@router.get("/summary")
async def get_analytics_summary(user: dict = Depends(get_current_user)):
    alerts = await alert_service.get_alerts(limit=1000)
    
    total_alerts = len(alerts)
    critical_count = sum(1 for a in alerts if a.get("severity") == "CRITICAL")
    high_count = sum(1 for a in alerts if a.get("severity") == "HIGH")
    warning_count = sum(1 for a in alerts if a.get("severity") == "WARNING")
    resolved_count = sum(1 for a in alerts if a.get("resolved") is True)
    active_count = total_alerts - resolved_count

    # Breakdown by category
    category_counts = {
        "physical_altercation": 0,
        "scream_detected": 0,
        "weapon_detected": 0,
        "glass_breaking": 0,
        "gunshot_or_explosion": 0
    }

    for a in alerts:
        for cls in a.get("detected_classes", []):
            if cls in category_counts:
                category_counts[cls] += 1
            else:
                category_counts[cls] = 1

    avg_video_score = round(sum(a.get("video_score", 0) for a in alerts) / max(total_alerts, 1), 3)
    avg_audio_score = round(sum(a.get("audio_score", 0) for a in alerts) / max(total_alerts, 1), 3)

    return {
        "total_alerts": total_alerts,
        "active_alerts": active_count,
        "resolved_alerts": resolved_count,
        "severity_breakdown": {
            "CRITICAL": critical_count,
            "HIGH": high_count,
            "WARNING": warning_count
        },
        "category_breakdown": category_counts,
        "avg_confidence": {
            "video": avg_video_score,
            "audio": avg_audio_score,
            "fused": round((avg_video_score * 0.6 + avg_audio_score * 0.4), 3)
        },
        "system_status": {
            "video_stream": f"ONLINE ({video_detector.status})",
            "audio_stream": f"ONLINE ({audio_detector.status})",
            "fusion_engine": "ACTIVE",
            # Measured, not claimed: last single-request inference latency per
            # modality. null until the first request has run.
            "latency_ms": {
                "video": video_detector.last_latency_ms,
                "audio": audio_detector.last_latency_ms,
            },
        }
    }
