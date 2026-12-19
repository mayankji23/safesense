import cv2
import numpy as np
import base64
import time
import logging

logger = logging.getLogger(__name__)


class VideoViolenceDetector:
    """
    Video violence detection service.
    
    Uses YOLOv8-based detection (person/weapon/pose analysis) as primary engine.
    Falls back to OpenCV heuristic pipeline if ultralytics/YOLOv8 is not installed.
    
    The ML module (backend/app/ml/yolo_violence_detector.py) handles:
    - Person detection and counting
    - Weapon detection (knife, scissors, etc.)
    - Pose-based aggression analysis
    - Person proximity scoring
    - Custom violence classifier (if trained model weights are available)
    """

    def __init__(self):
        self.ml_detector = None
        self.model_loaded = False
        self.prev_frame_gray = None
        self.last_latency_ms = None
        self._initialized = False
        # NOTE: heavy model loading is deferred to the first request
        # (_ensure_initialized) so server startup never blocks on
        # multi-hundred-MB downloads.

    @property
    def status(self) -> str:
        """Honest load state for /health and analytics."""
        if not self._initialized:
            return "pending (loads on first request)"
        return "yolov8" if self.model_loaded else "opencv-fallback"

    def _ensure_initialized(self):
        if self._initialized:
            return
        self._initialized = True
        self._init_detector()

    def _init_detector(self):
        """Initialize the detection pipeline — try ML module first, then fallback."""
        try:
            from app.ml.yolo_violence_detector import YoloViolenceDetector
            self.ml_detector = YoloViolenceDetector()
            self.model_loaded = self.ml_detector.model_loaded
            if self.model_loaded:
                logger.info("✅ Using YOLOv8 ML pipeline for video violence detection.")
            else:
                logger.info("ℹ️ YOLOv8 not available. ML module loaded with OpenCV fallback.")
        except Exception as e:
            logger.info(f"ℹ️ ML module not available, using OpenCV fallback: {e}")
            self.model_loaded = False

    def process_frame(self, frame_bytes: bytes) -> dict:
        """
        Processes a raw frame image byte stream and returns detection scores & metadata.
        
        Args:
            frame_bytes: Raw image bytes (JPEG/PNG encoded)
            
        Returns:
            dict with keys: score, detected_classes, latency_ms
            (plus persons, weapons, bboxes when ML module is active)
        """
        self._ensure_initialized()
        start_time = time.time()

        # Decode image
        nparr = np.frombuffer(frame_bytes, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

        if img is None:
            result = {"score": 0.0, "detected_classes": [], "latency_ms": 0}
        elif self.ml_detector is not None:
            # Use ML module if available
            result = self.ml_detector.detect(img)
        else:
            result = self._fallback_result(img, start_time)

        self.last_latency_ms = result.get("latency_ms")
        return result

    def _fallback_result(self, img, start_time: float) -> dict:
        """OpenCV heuristic fallback when YOLOv8 is not available."""
        h, w, _ = img.shape
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (21, 21), 0)

        # Calculate optical motion flow / intensity
        motion_score = 0.0
        if self.prev_frame_gray is not None and self.prev_frame_gray.shape == gray.shape:
            frame_diff = cv2.absdiff(self.prev_frame_gray, gray)
            thresh = cv2.threshold(frame_diff, 25, 255, cv2.THRESH_BINARY)[1]
            motion_score = np.sum(thresh) / (w * h * 255.0)

        self.prev_frame_gray = gray

        detected_classes = []
        violence_score = 0.0

        # OpenCV Fallback heuristic (Motion + Contrast + Edge Dynamics)
        edges = cv2.Canny(gray, 50, 150)
        edge_density = np.sum(edges) / (w * h * 255.0)

        # Algorithmic motion energy calculation
        energy = (motion_score * 4.5) + (edge_density * 0.5)
        violence_score = float(np.clip(energy, 0.05, 0.94))

        if violence_score > 0.65:
            detected_classes.append("rapid_motion_violence")
        if edge_density > 0.15 and violence_score > 0.50:
            detected_classes.append("aggressive_interaction")

        latency_ms = round((time.time() - start_time) * 1000, 2)

        return {
            "score": round(float(violence_score), 3),
            "detected_classes": list(set(detected_classes)),
            "frame_w": w,
            "frame_h": h,
            "latency_ms": latency_ms
        }


video_detector = VideoViolenceDetector()
