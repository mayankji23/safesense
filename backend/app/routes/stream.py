from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
import json
import base64
import asyncio
import logging

import cv2
import numpy as np

from app.services.video_detector import video_detector
from app.services.audio_detector import audio_detector
from app.services.fusion_engine import fusion_engine
from app.services.alert_service import alert_service
from app.services.sms_alert_service import sms_alert_service
from app.models.alert import AlertCreate
from app.routes.auth import get_current_user

logger = logging.getLogger(__name__)
router = APIRouter()

# How long a cached modality result stays valid without fresh input.
# The video cache stops the threat gauge flickering to 0 on audio-only
# messages; the audio cache keeps every fusion step genuinely multimodal.
VIDEO_CACHE_TTL = 2.0  # seconds
AUDIO_CACHE_TTL = 3.0  # seconds


def _parse_ws_message(message: dict):
    """Extract (video_bytes, audio_bytes, weights) from a WebSocket message."""
    video_bytes = None
    audio_bytes = None
    weights = None

    if "bytes" in message and message["bytes"]:
        # Binary payload (video frame or audio chunk)
        raw = message["bytes"]
        # Determine payload type from header signature or frame size
        if len(raw) > 5000:
            video_bytes = raw
        else:
            audio_bytes = raw

    elif "text" in message and message["text"]:
        try:
            payload = json.loads(message["text"])
            if payload.get("video_frame"):
                frame_str = payload["video_frame"]
                if "," in frame_str:
                    frame_str = frame_str.split(",")[1]
                video_bytes = base64.b64decode(frame_str)

            if payload.get("audio_chunk"):
                audio_str = payload["audio_chunk"]
                if "," in audio_str:
                    audio_str = audio_str.split(",")[1]
                audio_bytes = base64.b64decode(audio_str)

            if "weights" in payload:
                w = payload["weights"]
                weights = {
                    "video": w.get("video", 0.6),
                    "audio": w.get("audio", 0.4),
                    "threshold": w.get("threshold", 0.70),
                }
        except Exception as e:
            logger.warning(f"Error parsing WS text frame: {e}")

    return video_bytes, audio_bytes, weights


def _make_thumbnail(video_bytes: bytes, max_width: int = 320):
    """
    Build a valid small JPEG data-URL thumbnail from raw frame bytes.

    (The old code stored video_bytes[:20000] — a truncated JPEG that can
    never decode — so alert thumbnails rendered as broken images.)
    """
    try:
        nparr = np.frombuffer(video_bytes, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        if img is None:
            return None
        h, w = img.shape[:2]
        if w > max_width:
            img = cv2.resize(img, (max_width, int(h * max_width / w)))
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 60])
        if not ok:
            return None
        return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("utf-8")
    except Exception as e:
        logger.warning(f"Thumbnail build failed: {e}")
        return None


def _empty_video_res():
    return {"score": 0.0, "detected_classes": [], "latency_ms": 0}


def _empty_audio_res():
    return {"score": 0.0, "detected_classes": [], "latency_ms": 0}


@router.websocket("/ws/stream")
async def websocket_stream(websocket: WebSocket):
    await websocket.accept()

    # Optional auth: ?token=<jwt>. Present + invalid -> close. Absent -> allowed
    # (local-demo mode; REST APIs still require auth).
    token = websocket.query_params.get("token")
    if token:
        from app.routes.auth import get_user_from_token
        if await get_user_from_token(token) is None:
            await websocket.close(code=4401)
            return

    alert_service.register_websocket(websocket)
    logger.info("New WebSocket surveillance stream connected.")

    # ── Latest-frame-only pipeline ────────────────────────────────────
    # The browser sends ~15 frames/sec, but YOLO inference on CPU is slower
    # than that. Processing EVERY frame in FIFO order made the result queue
    # grow forever, so the UI lagged further behind reality the longer the
    # demo ran. Now the receiver task only keeps the NEWEST frame / audio
    # chunk; the inference loop always works on fresh input. Fewer results
    # per second, but each one is current — freshness beats completeness live.
    latest = {"video": None, "audio": None, "weights": None}
    new_data = asyncio.Event()
    closed = False

    async def receiver():
        nonlocal closed
        try:
            while True:
                message = await websocket.receive()
                v, a, w = _parse_ws_message(message)
                if v is not None:
                    latest["video"] = v
                if a is not None:
                    latest["audio"] = a
                if w is not None:
                    latest["weights"] = w
                if v is not None or a is not None or w is not None:
                    # Wake the inference loop. Anything already waiting in
                    # the slots is simply overwritten — old frames drop.
                    new_data.set()
        except WebSocketDisconnect:
            pass
        except Exception as e:
            logger.error(f"WS receiver error: {e}")
        finally:
            closed = True
            new_data.set()

    recv_task = asyncio.create_task(receiver())

    last_alert_time = 0.0
    # Cached modality results so audio-only messages fuse against the last
    # video result (instead of video_score=0 flickering the gauge).
    last_video_res = _empty_video_res()
    last_video_at = 0.0
    last_audio_res = _empty_audio_res()
    last_audio_at = 0.0

    async def safe_video_infer(frame_bytes: bytes):
        try:
            return await asyncio.to_thread(video_detector.process_frame, frame_bytes)
        except Exception as e:
            logger.warning(f"Video inference failed on a frame: {e}")
            return _empty_video_res()

    async def safe_audio_infer(chunk_bytes: bytes):
        try:
            return await asyncio.to_thread(audio_detector.process_audio_buffer, chunk_bytes)
        except Exception as e:
            logger.warning(f"Audio inference failed on a chunk: {e}")
            return _empty_audio_res()

    try:
        while not closed:
            await new_data.wait()
            new_data.clear()
            if closed:
                break

            now = asyncio.get_event_loop().time()

            # Take the newest inputs; anything arriving while we infer lands
            # in the slots for the next cycle.
            video_bytes = latest["video"]
            latest["video"] = None
            audio_bytes = latest["audio"]
            latest["audio"] = None
            weights = latest["weights"]
            if weights:
                fusion_engine.set_weights(
                    video_weight=weights["video"],
                    audio_weight=weights["audio"],
                    threshold=weights["threshold"],
                )

            # Expire stale modality caches so old scores don't linger forever.
            if now - last_video_at > VIDEO_CACHE_TTL:
                last_video_res = _empty_video_res()
            if now - last_audio_at > AUDIO_CACHE_TTL:
                last_audio_res = _empty_audio_res()

            v_res, a_res = last_video_res, last_audio_res

            # Run whichever detectors have fresh input, concurrently — a slow
            # video frame must not head-of-line-block the audio chunk behind
            # it (or vice versa). One corrupt frame can no longer kill the
            # whole stream either.
            jobs = []
            if video_bytes:
                jobs.append(safe_video_infer(video_bytes))
            if audio_bytes:
                jobs.append(safe_audio_infer(audio_bytes))
            if jobs:
                results = await asyncio.gather(*jobs)
                idx = 0
                if video_bytes:
                    v_res = results[idx]
                    idx += 1
                    last_video_res, last_video_at = v_res, now
                if audio_bytes:
                    a_res = results[idx]
                    last_audio_res, last_audio_at = a_res, now

            # Perform Multimodal Fusion
            fusion_res = fusion_engine.process(v_res, a_res)

            # Send immediate response back to client
            response_payload = {
                "type": "DETECTION_RESULT",
                "timestamp": asyncio.get_event_loop().time(),
                "video_score": fusion_res["video_score"],
                "audio_score": fusion_res["audio_score"],
                "combined_score": fusion_res["combined_score"],
                "severity": fusion_res["severity"],
                "is_alert": fusion_res["is_alert"],
                "detected_classes": fusion_res["detected_classes"],
                "bboxes": v_res.get("bboxes", []),
                "persons": v_res.get("persons", 0),
                "weapons": v_res.get("weapons", []),
                "frame_w": v_res.get("frame_w", 0),
                "frame_h": v_res.get("frame_h", 0),
                "latency": {
                    "video_ms": v_res["latency_ms"],
                    "audio_ms": a_res["latency_ms"]
                }
            }

            await websocket.send_json(response_payload)

            # Auto-generate database alert if threshold exceeded (rate-limited to 1 alert per 5 sec per session)
            current_time = asyncio.get_event_loop().time()
            if fusion_res["is_alert"] and (current_time - last_alert_time) > 5.0:
                last_alert_time = current_time
                thumb_str = _make_thumbnail(video_bytes) if video_bytes else None

                alert_in = AlertCreate(
                    type="combined",
                    source="Live Feed - Browser Cam/Mic",
                    video_score=fusion_res["video_score"],
                    audio_score=fusion_res["audio_score"],
                    combined_score=fusion_res["combined_score"],
                    detected_classes=fusion_res["detected_classes"],
                    severity=fusion_res["severity"],
                    notes="Real-time live surveillance stream threat detected.",
                    thumbnail_base64=thumb_str
                )
                asyncio.create_task(alert_service.create_alert(alert_in))

                # Trigger SMS alert for critical threats (in a thread: the
                # HTTP call must never stall the inference loop)
                if fusion_res["severity"] in ["CRITICAL", "HIGH"]:
                    from app.routes.safety import sms_config
                    if sms_config.get("enabled") and sms_config.get("phone"):
                        asyncio.create_task(asyncio.to_thread(
                            sms_alert_service.send_threat_alert,
                            phone_numbers=[sms_config["phone"]],
                            alert_data={
                                "severity": fusion_res["severity"],
                                "combined_score": fusion_res["combined_score"],
                                "detected_classes": fusion_res["detected_classes"],
                            },
                        ))

    except WebSocketDisconnect:
        logger.info("WebSocket surveillance stream disconnected.")
    except Exception as e:
        logger.error(f"WebSocket stream error: {e}")
    finally:
        recv_task.cancel()
        try:
            await recv_task
        except asyncio.CancelledError:
            pass
        except Exception:
            pass
        alert_service.unregister_websocket(websocket)


# ─── CCTV / RTSP Camera Endpoints ───────────────────────────

from app.services.rtsp_camera import rtsp_manager

@router.websocket("/ws/cctv")
async def websocket_cctv(websocket: WebSocket):
    """
    WebSocket endpoint for CCTV/RTSP camera streaming.

    Client sends JSON: {"action": "start", "url": "rtsp://...", "stream_id": "cam1"}
    Server streams back detection results for each frame.

    Auth is mandatory here (unlike the optional check on /ws/stream):
    this endpoint makes the server open a client-supplied camera URL,
    so an unauthenticated caller must not be able to drive it.
    Browsers cannot set headers on a WebSocket, so the JWT travels as
    ?token=<jwt> — same pattern as /ws/stream.
    """
    await websocket.accept()

    token = websocket.query_params.get("token")
    user = None
    if token:
        from app.routes.auth import get_user_from_token
        user = await get_user_from_token(token)
    if user is None:
        logger.warning("CCTV WebSocket rejected: missing or invalid token.")
        await websocket.close(code=4401)
        return

    logger.info("New CCTV WebSocket connection.")

    try:
        while True:
            message = await websocket.receive()

            if "text" in message and message["text"]:
                try:
                    payload = json.loads(message["text"])
                    action = payload.get("action", "")

                    if action == "start":
                        url = payload.get("url", "")
                        stream_id = payload.get("stream_id", None)

                        if not url:
                            await websocket.send_json({
                                "type": "CAMERA_ERROR",
                                "error": "No camera URL provided."
                            })
                            continue

                        # Start processing the camera feed
                        await rtsp_manager.start_stream(websocket, url, stream_id)

                    elif action == "stop":
                        stream_id = payload.get("stream_id", "")
                        if stream_id:
                            rtsp_manager.stop_stream(stream_id)
                        else:
                            rtsp_manager.stop_all()
                        await websocket.send_json({
                            "type": "CAMERA_STOPPED",
                            "stream_id": stream_id
                        })

                    elif action == "list":
                        streams = rtsp_manager.get_active_streams()
                        await websocket.send_json({
                            "type": "CAMERA_LIST",
                            "streams": streams
                        })

                except Exception as e:
                    logger.error(f"CCTV WebSocket error: {e}")
                    await websocket.send_json({
                        "type": "CAMERA_ERROR",
                        "error": str(e)
                    })

    except WebSocketDisconnect:
        logger.info("CCTV WebSocket disconnected.")
        rtsp_manager.stop_all()
    except Exception as e:
        logger.error(f"CCTV WebSocket error: {e}")
        rtsp_manager.stop_all()


@router.get("/api/cameras")
async def list_cameras(user: dict = Depends(get_current_user)):
    """List all active camera streams (authenticated users only)."""
    return {
        "cameras": rtsp_manager.get_active_streams(),
        "total": len(rtsp_manager.active_streams)
    }
