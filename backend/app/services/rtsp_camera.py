"""
RTSP/IP Camera Stream Reader for SafeSense.

Connects to CCTV cameras via RTSP URL, reads frames using OpenCV,
runs them through the AI detection pipeline, and broadcasts results
via WebSocket to connected clients.

Supported camera formats:
- RTSP: rtsp://username:password@ip:port/stream
- HTTP: http://ip:port/video
- Local USB camera: 0, 1, 2 (device index)
"""

import cv2
import numpy as np
import base64
import asyncio
import time
import logging
import threading

from app.services.video_detector import video_detector
from app.services.audio_detector import audio_detector
from app.services.fusion_engine import fusion_engine
from app.services.alert_service import alert_service
from app.services.sms_alert_service import sms_alert_service
from app.models.alert import AlertCreate

logger = logging.getLogger(__name__)


class RTSPCameraManager:
    """
    Manages RTSP/IP camera connections and real-time AI processing.
    
    Supports:
    - RTSP streams (most CCTV/IP cameras)
    - HTTP video streams
    - Local USB/built-in cameras (by device index)
    """

    def __init__(self):
        self.active_streams = {}  # stream_id -> stream_info
        self.stop_flags = {}  # stream_id -> threading.Event

    def get_active_streams(self) -> list:
        """Get list of active camera streams."""
        streams = []
        for sid, info in self.active_streams.items():
            streams.append({
                "id": sid,
                "url": info.get("url_display", ""),
                "status": info.get("status", "unknown"),
                "fps": info.get("fps", 0),
                "frames_processed": info.get("frames_processed", 0),
                "alerts_generated": info.get("alerts_generated", 0),
            })
        return streams

    async def start_stream(self, websocket, stream_url: str, stream_id: str = None):
        """
        Start processing a camera stream and send results via WebSocket.
        
        Args:
            websocket: FastAPI WebSocket connection to send results to
            stream_url: RTSP URL, HTTP URL, or device index (as string)
            stream_id: Unique identifier for this stream
        """
        if stream_id is None:
            stream_id = f"cam_{int(time.time())}"

        # Parse stream source
        if stream_url.isdigit():
            source = int(stream_url)  # Local camera by index
            display_url = f"Local Camera {source}"
        else:
            source = stream_url
            # Hide password in display
            display_url = stream_url.split("@")[-1] if "@" in stream_url else stream_url

        logger.info(f"Connecting to camera: {display_url}")

        # Open camera using OpenCV
        cap = cv2.VideoCapture(source)

        if not cap.isOpened():
            await websocket.send_json({
                "type": "CAMERA_ERROR",
                "stream_id": stream_id,
                "error": f"Failed to connect to camera: {display_url}",
                "message": "Check the RTSP URL, username/password, and ensure the camera is online."
            })
            return

        # Get camera properties
        cam_fps = cap.get(cv2.CAP_PROP_FPS) or 15
        cam_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        cam_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

        # Freshness first: drop the driver's internal frame buffer so a slow
        # inference step can't make the displayed feed lag behind reality.
        # (Without this, OpenCV queues frames and the "live" view drifts.)
        try:
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass

        # Register stream
        stop_flag = threading.Event()
        self.stop_flags[stream_id] = stop_flag
        self.active_streams[stream_id] = {
            "url_display": display_url,
            "status": "connected",
            "fps": cam_fps,
            "resolution": f"{cam_width}x{cam_height}",
            "frames_processed": 0,
            "alerts_generated": 0,
            "started_at": time.time(),
        }

        await websocket.send_json({
            "type": "CAMERA_CONNECTED",
            "stream_id": stream_id,
            "camera": display_url,
            "resolution": f"{cam_width}x{cam_height}",
            "fps": cam_fps,
        })

        logger.info(f"Camera connected: {display_url} ({cam_width}x{cam_height} @ {cam_fps}fps)")

        # Processing loop
        last_alert_time = 0
        target_fps = min(cam_fps, 10)  # Process at max 10 FPS to save CPU
        frame_interval = 1.0 / target_fps
        frame_count = 0

        try:
            while not stop_flag.is_set():
                loop_start = time.time()

                ret, frame = cap.read()
                if not ret:
                    # Try to reconnect once
                    logger.warning(f"Lost connection to {display_url}, attempting reconnect...")
                    cap.release()
                    await asyncio.sleep(2)
                    cap = cv2.VideoCapture(source)
                    if not cap.isOpened():
                        await websocket.send_json({
                            "type": "CAMERA_DISCONNECTED",
                            "stream_id": stream_id,
                            "error": "Camera connection lost. Reconnection failed."
                        })
                        break
                    continue

                frame_count += 1

                # Resize for faster processing (max 640px wide)
                if cam_width > 640:
                    scale = 640 / cam_width
                    frame = cv2.resize(frame, (640, int(cam_height * scale)))

                # Encode frame as JPEG bytes for the detector
                _, jpeg_bytes = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
                frame_bytes = jpeg_bytes.tobytes()

                # Run AI detection (in a thread: never block the event loop)
                v_res = await asyncio.to_thread(video_detector.process_frame, frame_bytes)
                a_res = {"score": 0.0, "detected_classes": [], "latency_ms": 0}

                # Multimodal fusion (video only for CCTV, audio score stays 0)
                fusion_res = fusion_engine.process(v_res, a_res)

                # Live thumbnail for the frontend — but NOT on every frame.
                # A full JPEG inside every detection message (~10/sec) was
                # megabytes/sec of JSON plus an image decode per frame, which
                # visibly stuttered the CCTV view. Every 5th frame (~2/sec)
                # is plenty for a "live" feel; the browser keeps showing the
                # last one in between.
                thumb_b64 = None
                if frame_count % 5 == 0 or fusion_res["is_alert"]:
                    thumb_frame = frame
                    if thumb_frame.shape[1] > 480:
                        scale = 480 / thumb_frame.shape[1]
                        thumb_frame = cv2.resize(
                            thumb_frame,
                            (480, int(thumb_frame.shape[0] * scale)),
                        )
                    _, thumb_bytes = cv2.imencode(
                        '.jpg', thumb_frame, [cv2.IMWRITE_JPEG_QUALITY, 35]
                    )
                    thumb_b64 = base64.b64encode(thumb_bytes.tobytes()).decode('utf-8')

                # Send result to frontend
                response = {
                    "type": "CAMERA_DETECTION",
                    "stream_id": stream_id,
                    "frame_number": frame_count,
                    "thumbnail": f"data:image/jpeg;base64,{thumb_b64}" if thumb_b64 else None,
                    "video_score": fusion_res["video_score"],
                    "audio_score": fusion_res["audio_score"],
                    "combined_score": fusion_res["combined_score"],
                    "severity": fusion_res["severity"],
                    "is_alert": fusion_res["is_alert"],
                    "detected_classes": fusion_res["detected_classes"],
                    "latency_ms": v_res.get("latency_ms", 0),
                    "bboxes": v_res.get("bboxes", []),
                    "persons": v_res.get("persons", 0),
                }

                try:
                    await websocket.send_json(response)
                except Exception:
                    break

                self.active_streams[stream_id]["frames_processed"] = frame_count

                # Auto-generate alert if threshold exceeded (rate-limited)
                current_time = time.time()
                if fusion_res["is_alert"] and (current_time - last_alert_time) > 5.0:
                    last_alert_time = current_time
                    self.active_streams[stream_id]["alerts_generated"] = \
                        self.active_streams[stream_id].get("alerts_generated", 0) + 1

                    alert_in = AlertCreate(
                        type="violence",
                        source=f"CCTV - {display_url}",
                        video_score=fusion_res["video_score"],
                        audio_score=0.0,
                        combined_score=fusion_res["combined_score"],
                        detected_classes=fusion_res["detected_classes"],
                        severity=fusion_res["severity"],
                        notes=f"Auto-detected from CCTV feed: {display_url}",
                        thumbnail_base64=f"data:image/jpeg;base64,{thumb_b64}"
                    )
                    asyncio.create_task(alert_service.create_alert(alert_in))

                    # SMS alert for critical threats
                    if fusion_res["severity"] in ["CRITICAL", "HIGH"]:
                        try:
                            from app.routes.safety import sms_config
                            if sms_config.get("enabled") and sms_config.get("phone"):
                                sms_alert_service.send_threat_alert(
                                    phone_numbers=[sms_config["phone"]],
                                    alert_data={
                                        "severity": fusion_res["severity"],
                                        "combined_score": fusion_res["combined_score"],
                                        "detected_classes": fusion_res["detected_classes"],
                                    }
                                )
                        except Exception:
                            pass

                    logger.info(
                        f"CCTV Alert: {fusion_res['severity']} from {display_url} "
                        f"(score: {fusion_res['combined_score']:.2f})"
                    )

                # Control frame rate
                elapsed = time.time() - loop_start
                sleep_time = frame_interval - elapsed
                if sleep_time > 0:
                    await asyncio.sleep(sleep_time)

        except Exception as e:
            logger.error(f"CCTV stream error: {e}")
        finally:
            cap.release()
            self.active_streams[stream_id]["status"] = "disconnected"
            self.stop_flags.pop(stream_id, None)
            logger.info(f"Camera stream ended: {display_url} (processed {frame_count} frames)")

    def stop_stream(self, stream_id: str):
        """Stop a camera stream."""
        flag = self.stop_flags.get(stream_id)
        if flag:
            flag.set()
            return True
        return False

    def stop_all(self):
        """Stop all active camera streams."""
        for flag in self.stop_flags.values():
            flag.set()


# Global singleton
rtsp_manager = RTSPCameraManager()
