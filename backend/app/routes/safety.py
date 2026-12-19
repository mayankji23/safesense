from fastapi import APIRouter, Depends
from pydantic import BaseModel
from typing import List, Optional
import json
import logging
from datetime import datetime
from pathlib import Path

from app.services.sms_alert_service import sms_alert_service
from app.routes.auth import get_current_user

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/safety", tags=["Women Safety"])


class SOSRequest(BaseModel):
    """SOS emergency alert request."""
    contacts: List[dict]  # [{name, phone}]
    location: dict  # {lat, lng}
    trigger_type: str = "button"  # button | shake | scream_detected
    timestamp: Optional[str] = None


class ContactSaveRequest(BaseModel):
    """Save emergency contacts."""
    contacts: List[dict]  # [{name, phone}]


class SMSConfigRequest(BaseModel):
    """SMS alert configuration."""
    phone_number: str
    enabled: bool = True


# Contacts + SMS config persist to a JSON file so they survive backend
# restarts (previously in-memory only — everything was lost on restart).
_STORE_PATH = Path(__file__).resolve().parent.parent / "data" / "safety_store.json"


def _load_store() -> dict:
    try:
        if _STORE_PATH.exists():
            return json.loads(_STORE_PATH.read_text(encoding="utf-8"))
    except Exception as e:
        logger.warning(f"Could not load safety store: {e}")
    return {}


def _save_store() -> None:
    try:
        _STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
        _STORE_PATH.write_text(
            json.dumps(
                {"contacts": stored_contacts.get("list", []), "sms_config": sms_config},
                indent=2,
            ),
            encoding="utf-8",
        )
    except Exception as e:
        logger.warning(f"Could not save safety store: {e}")


_store = _load_store()
stored_contacts = {"list": _store.get("contacts", [])}
sms_config = _store.get("sms_config", {"phone": "", "enabled": False})
# Normalize in case an old/partial file exists.
sms_config.setdefault("phone", "")
sms_config.setdefault("enabled", False)


@router.post("/sos")
async def trigger_sos(request: SOSRequest, user: dict = Depends(get_current_user)):
    """
    Trigger SOS emergency alert.
    Sends SMS with GPS location to all emergency contacts.
    """
    timestamp = request.timestamp or datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Extract phone numbers from contacts
    phone_numbers = [c.get("phone", "") for c in request.contacts if c.get("phone")]

    if not phone_numbers:
        return {
            "status": "no_contacts",
            "message": "No emergency contacts configured. Please add contacts first.",
            "sent": 0
        }

    # Send SOS via SMS
    result = sms_alert_service.send_sos_alert(
        phone_numbers=phone_numbers,
        location=request.location,
        trigger_type=request.trigger_type
    )

    logger.info(
        f"SOS triggered via {request.trigger_type} | "
        f"Location: {request.location} | "
        f"Contacts: {len(phone_numbers)} | "
        f"Sent: {result['sent']} | Simulated: {result['simulated']}"
    )

    # Honest top-level status: never claim "sent" when the provider only
    # simulated (or failed). The per-number truth stays in sms_result.
    if result["sent"]:
        sos_status = "sos_sent"
        sos_message = f"SOS alert sent to {result['sent']} contact(s)"
    elif result["simulated"]:
        sos_status = "sos_simulated"
        sos_message = (
            f"SOS simulated for {result['simulated']} contact(s) — "
            "no SMS provider configured, nothing was delivered. "
            "Set FAST2SMS_API_KEY for real delivery."
        )
    else:
        sos_status = "sos_failed"
        sos_message = "SOS SMS failed to send. Check provider configuration."

    return {
        "status": sos_status,
        "message": sos_message,
        "provider": sms_alert_service.provider,
        "trigger_type": request.trigger_type,
        "location": request.location,
        "timestamp": timestamp,
        "sms_result": result
    }


@router.post("/contacts")
async def save_contacts(request: ContactSaveRequest, user: dict = Depends(get_current_user)):
    """Save emergency contacts."""
    stored_contacts["list"] = request.contacts
    _save_store()
    return {
        "status": "saved",
        "count": len(request.contacts),
        "contacts": request.contacts
    }


@router.get("/contacts")
async def get_contacts(user: dict = Depends(get_current_user)):
    """Get saved emergency contacts."""
    return {
        "contacts": stored_contacts.get("list", [])
    }


@router.post("/sms-config")
async def configure_sms(request: SMSConfigRequest, user: dict = Depends(get_current_user)):
    """Configure SMS alert settings."""
    sms_config["phone"] = request.phone_number
    sms_config["enabled"] = request.enabled
    _save_store()
    return {
        "status": "configured",
        "phone": request.phone_number,
        "enabled": request.enabled,
        "twilio_active": sms_alert_service.twilio_configured,
        "provider": sms_alert_service.provider,
        "simulated": sms_alert_service.provider == "simulated"
    }


@router.get("/sms-config")
async def get_sms_config(user: dict = Depends(get_current_user)):
    """Get current SMS configuration."""
    return {
        "phone": sms_config.get("phone", ""),
        "enabled": sms_config.get("enabled", False),
        "twilio_active": sms_alert_service.twilio_configured,
        "provider": sms_alert_service.provider,
        "simulated": sms_alert_service.provider == "simulated"
    }


@router.post("/send-alert")
async def send_sms_alert(alert_data: dict, user: dict = Depends(get_current_user)):
    """
    Manually send SMS alert to configured phone number.
    Used by the stream route when threats are detected.
    """
    phone = sms_config.get("phone", "")
    enabled = sms_config.get("enabled", False)

    if not enabled or not phone:
        return {"status": "disabled", "message": "SMS alerts not configured"}

    result = sms_alert_service.send_threat_alert(
        phone_numbers=[phone],
        alert_data=alert_data
    )

    # Honest status: "sent" only when the provider really delivered.
    if result["sent"]:
        return {"status": "sent", "result": result}
    if result["simulated"]:
        return {
            "status": "simulated",
            "message": "SMS provider not configured — alert simulated, not delivered.",
            "result": result,
        }
    if result["details"] and all(d.get("status") == "rate_limited" for d in result["details"]):
        return {
            "status": "rate_limited",
            "message": "SMS skipped: an alert was already sent to this number within the last 30 seconds.",
            "result": result,
        }
    return {"status": "failed", "result": result}
