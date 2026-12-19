"""
SMS Alert Service for SafeSense.

Sends instant threat / SOS alerts to emergency contacts via a real SMS provider,
and falls back to an honest "simulated" mode when no provider is configured.

Supported providers (auto-selected — first configured wins):
  1. Twilio    — env: TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_PHONE_NUMBER
  2. Fast2SMS  — env: FAST2SMS_API_KEY  (free signup tier, works with Indian numbers)
  3. Simulated — no provider configured; alerts are logged, never claimed as sent.

Force a provider with: SMS_PROVIDER=twilio | fast2SMS | fast2sms | simulated

Fast2SMS setup (free):
  1. Sign up at https://www.fast2sms.com (Indian mobile number + OTP, no card)
  2. Copy your API key from the dashboard
  3. Set FAST2SMS_API_KEY before starting the backend
"""

import os
import time
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

FAST2SMS_URL = "https://www.fast2sms.com/dev/bulkV2"


class SMSAlertService:
    """
    Sends SMS alerts to emergency contacts when threats are detected.
    Rate-limited to prevent spam (max 1 SMS per 30 seconds per phone number).
    """

    def __init__(self):
        # --- Twilio state ---
        self.twilio_client = None
        self.twilio_configured = False
        self.twilio_phone = None

        # --- Fast2SMS state ---
        self.fast2sms_api_key = os.environ.get("FAST2SMS_API_KEY", "").strip()
        self.fast2sms_configured = bool(self.fast2sms_api_key)

        # --- Provider selection ---
        # Explicit override wins; otherwise first configured provider wins.
        override = os.environ.get("SMS_PROVIDER", "").strip().lower()
        self._init_twilio()

        if override == "twilio" and self.twilio_configured:
            self.provider = "twilio"
        elif override in ("fast2sms", "f2s") and self.fast2sms_configured:
            self.provider = "fast2sms"
        elif override == "simulated":
            self.provider = "simulated"
        elif self.twilio_configured:
            self.provider = "twilio"
        elif self.fast2sms_configured:
            self.provider = "fast2sms"
        else:
            self.provider = "simulated"

        if self.provider == "simulated":
            logger.info(
                "No SMS provider configured (set TWILIO_* or FAST2SMS_API_KEY). "
                "SMS alerts will run in SIMULATED mode — logged only, never claimed as sent."
            )
        else:
            logger.info(f"SMS provider active: {self.provider}")

        self.last_sent = {}  # phone -> timestamp (for rate limiting)
        self.rate_limit_seconds = 30

    # ------------------------------------------------------------------ setup
    def _init_twilio(self):
        """Initialize Twilio client from environment variables."""
        account_sid = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
        auth_token = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
        self.twilio_phone = os.environ.get("TWILIO_PHONE_NUMBER", "").strip()

        if account_sid and auth_token and self.twilio_phone:
            try:
                from twilio.rest import Client
                self.twilio_client = Client(account_sid, auth_token)
                self.twilio_configured = True
                logger.info("Twilio SMS service configured successfully.")
            except ImportError:
                logger.info("Twilio package not installed. Install with: pip install twilio")
            except Exception as e:
                logger.warning(f"Twilio initialization failed: {e}")

    # ------------------------------------------------------------------ helpers
    def _is_rate_limited(self, phone: str) -> bool:
        """Check if we've sent an SMS to this number recently."""
        last = self.last_sent.get(phone, 0)
        return (time.time() - last) < self.rate_limit_seconds

    @staticmethod
    def _to_fast2sms_number(phone: str) -> str:
        """
        Fast2SMS expects 10-digit Indian mobile numbers.
        Accepts '+919876543210', '919876543210', '9876543210' -> '9876543210'.
        """
        digits = "".join(c for c in phone if c.isdigit())
        if digits.startswith("91") and len(digits) == 12:
            digits = digits[2:]
        return digits

    def _send_via_twilio(self, phone: str, message_body: str) -> dict:
        """Send one SMS through Twilio. Returns a detail dict."""
        try:
            message = self.twilio_client.messages.create(
                body=message_body,
                from_=self.twilio_phone,
                to=phone,
            )
            logger.info(f"SMS sent via Twilio to {phone}")
            return {"phone": phone, "provider": "twilio", "status": "sent", "sid": message.sid}
        except Exception as e:
            logger.error(f"Twilio send failed to {phone}: {e}")
            return {"phone": phone, "provider": "twilio", "status": "failed", "error": str(e)}

    def _send_via_fast2sms(self, phone: str, message_body: str) -> dict:
        """Send one SMS through Fast2SMS (route=q quick transactional route)."""
        try:
            import requests
        except ImportError:
            return {
                "phone": phone, "provider": "fast2sms", "status": "failed",
                "error": "requests package not installed (pip install requests)",
            }

        number = self._to_fast2sms_number(phone)
        if len(number) != 10:
            return {
                "phone": phone, "provider": "fast2sms", "status": "invalid_number",
                "error": f"Fast2SMS needs a 10-digit Indian number, got '{phone}'",
            }

        try:
            resp = requests.post(
                FAST2SMS_URL,
                headers={"authorization": self.fast2sms_api_key},
                data={
                    "route": "q",
                    "message": message_body,
                    "language": "english",
                    "numbers": number,
                },
                timeout=15,
            )
            data = resp.json()
            if data.get("return") is True:
                logger.info(f"SMS sent via Fast2SMS to {number}")
                return {
                    "phone": phone, "provider": "fast2sms", "status": "sent",
                    "request_id": data.get("request_id"),
                }
            logger.error(f"Fast2SMS rejected SMS to {number}: {data}")
            return {
                "phone": phone, "provider": "fast2sms", "status": "failed",
                "error": str(data.get("message", data)),
            }
        except Exception as e:
            logger.error(f"Fast2SMS send failed to {phone}: {e}")
            return {"phone": phone, "provider": "fast2sms", "status": "failed", "error": str(e)}

    def _dispatch(self, phone: str, message_body: str) -> dict:
        """
        Send one message via the active provider.
        Returns a detail dict that ALWAYS states honestly what happened.
        """
        if self.provider == "twilio" and self.twilio_client:
            return self._send_via_twilio(phone, message_body)
        if self.provider == "fast2sms":
            return self._send_via_fast2sms(phone, message_body)
        # Simulated mode — logged, never claimed as sent.
        logger.info(f"[SIMULATED] SMS to {phone}: {message_body[:80]}...")
        return {
            "phone": phone, "provider": "simulated", "status": "simulated",
            "message": message_body,
        }

    def _send_to_list(self, phone_numbers: list, message_body: str) -> dict:
        """Shared send loop with validation + rate limiting + honest results."""
        results = {"sent": 0, "failed": 0, "simulated": 0, "details": []}

        for phone in phone_numbers:
            if not phone or len("".join(c for c in phone if c.isdigit())) < 10:
                results["details"].append({"phone": phone, "status": "invalid_number"})
                results["failed"] += 1
                continue

            if self._is_rate_limited(phone):
                results["details"].append(
                    {"phone": phone, "provider": self.provider, "status": "rate_limited"}
                )
                continue

            detail = self._dispatch(phone, message_body)
            status = detail["status"]
            if status == "sent":
                results["sent"] += 1
                self.last_sent[phone] = time.time()
            elif status == "simulated":
                results["simulated"] += 1
                self.last_sent[phone] = time.time()
            else:
                results["failed"] += 1
            results["details"].append(detail)

        return results

    # ------------------------------------------------------------------ public API
    def send_threat_alert(self, phone_numbers: list, alert_data: dict) -> dict:
        """
        Send threat alert SMS to a list of phone numbers.

        Args:
            phone_numbers: List of phone numbers (e.g., ["+919876543210"])
            alert_data: Dict with keys: severity, combined_score, detected_classes, timestamp

        Returns:
            Dict with sent / failed / simulated counts and per-number details.
        """
        severity = alert_data.get("severity", "HIGH")
        score = alert_data.get("combined_score", 0.0)
        classes = alert_data.get("detected_classes", [])
        timestamp = alert_data.get("timestamp", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

        threat_types = ", ".join(classes) if classes else "Unknown Threat"
        score_pct = round(score * 100)

        message_body = (
            f"[SafeSense ALERT] {severity} Threat Detected!\n"
            f"Type: {threat_types}\n"
            f"Confidence: {score_pct}%\n"
            f"Time: {timestamp}\n"
            f"Action Required: Check SafeSense dashboard immediately."
        )
        return self._send_to_list(phone_numbers, message_body)

    def send_sos_alert(self, phone_numbers: list, location: dict, trigger_type: str = "button") -> dict:
        """
        Send SOS emergency alert with GPS location.

        Args:
            phone_numbers: List of emergency contact phone numbers
            location: Dict with lat, lng keys
            trigger_type: How SOS was triggered (button/shake/scream_detected)
        """
        lat = location.get("lat", 0)
        lng = location.get("lng", 0)
        maps_link = f"https://maps.google.com/?q={lat},{lng}"

        trigger_msg = {
            "button": "SOS button was pressed",
            "shake": "Phone shake detected",
            "scream_detected": "Scream/distress sound detected by AI",
        }.get(trigger_type, "SOS activated")

        message_body = (
            f"[SafeSense SOS] EMERGENCY ALERT!\n"
            f"Trigger: {trigger_msg}\n"
            f"Location: {maps_link}\n"
            f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"Please check on this person immediately!"
        )
        return self._send_to_list(phone_numbers, message_body)


# Global singleton
sms_alert_service = SMSAlertService()
