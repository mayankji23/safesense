"""
Auth regression tests for SafeSense.

Covers the fixes for three audit findings:
  1. /ws/cctv was unauthenticated while making the server open a
     client-supplied camera URL  -> now requires a valid ?token=<jwt>.
  2. GET /api/cameras was unauthenticated -> now requires Bearer auth.
  3. Signup accepted a client-supplied role -> role is always "user";
     admin comes only from the demo seed / direct DB access.

Also guards that the demo-seed admin login still works.

Runs against the in-memory fallback store (no MongoDB needed) and does
not trigger the startup event, so no database connection is attempted.
OpenCV is stubbed only if it is not installed — these tests never touch
a camera; they only exercise auth behaviour.

Run (from backend/, with the project venv active):
    python -m pytest tests/test_auth.py -v
"""

import sys
import uuid
from unittest.mock import MagicMock

try:
    import cv2  # noqa: F401
except ImportError:
    sys.modules["cv2"] = MagicMock()

import pytest
from fastapi.testclient import TestClient
from jose import jwt
from starlette.websockets import WebSocketDisconnect

from app.config import settings
from app.database import in_memory_db
from app.main import app

# No `with` block: startup (Mongo connect) intentionally not run;
# db_manager defaults to the in-memory fallback.
client = TestClient(app, raise_server_exceptions=False)


def _unique_email() -> str:
    return f"test-{uuid.uuid4().hex[:10]}@example.com"


def _signup(email=None, password="test-password-123", **extra):
    payload = {"name": "Test User", "email": email or _unique_email(),
               "password": password}
    payload.update(extra)
    return client.post("/api/auth/signup", json=payload)


# ─── Finding 3: signup role escalation ──────────────────────────────

def test_signup_cannot_self_register_as_admin():
    email = _unique_email()
    res = _signup(email=email, role="admin")
    assert res.status_code == 200
    body = res.json()
    assert body["user"]["role"] == "user"

    # Stored record and JWT claim must agree — not just the response.
    stored = next(u for u in in_memory_db["users"] if u["email"] == email)
    assert stored["role"] == "user"
    claims = jwt.decode(body["access_token"], settings.SECRET_KEY,
                        algorithms=[settings.ALGORITHM])
    assert claims["role"] == "user"


def test_signup_without_role_defaults_to_user():
    res = _signup()
    assert res.status_code == 200
    assert res.json()["user"]["role"] == "user"


def test_demo_seed_admin_login_still_works():
    res = client.post("/api/auth/login", json={
        "email": "admin@safesense.ai", "password": "admin123"})
    assert res.status_code == 200
    assert res.json()["user"]["role"] == "admin"


# ─── Finding 2: GET /api/cameras ────────────────────────────────────

def test_cameras_rejects_unauthenticated():
    res = client.get("/api/cameras")
    assert res.status_code == 401


def test_cameras_rejects_garbage_token():
    res = client.get("/api/cameras",
                     headers={"Authorization": "Bearer not-a-real-token"})
    assert res.status_code == 401


def test_cameras_accepts_valid_token():
    token = _signup().json()["access_token"]
    res = client.get("/api/cameras",
                     headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200
    assert "cameras" in res.json()


# ─── Finding 1: /ws/cctv ────────────────────────────────────────────

def test_cctv_websocket_rejects_missing_token():
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect("/ws/cctv") as ws:
            ws.receive_json()
    assert exc.value.code == 4401


def test_cctv_websocket_rejects_garbage_token():
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect("/ws/cctv?token=garbage") as ws:
            ws.receive_json()
    assert exc.value.code == 4401


def test_cctv_websocket_accepts_valid_token():
    token = _signup().json()["access_token"]
    with client.websocket_connect(f"/ws/cctv?token={token}") as ws:
        ws.send_json({"action": "list"})
        msg = ws.receive_json()
    assert msg["type"] == "CAMERA_LIST"
