import time
from collections import deque
import numpy as np
import logging
from app.config import settings

logger = logging.getLogger(__name__)

class MultimodalFusionEngine:
    def __init__(self, window_sec: float = 1.5):
        self.video_weight = settings.DEFAULT_VIDEO_WEIGHT
        self.audio_weight = settings.DEFAULT_AUDIO_WEIGHT
        self.alert_threshold = settings.ALERT_THRESHOLD
        self.warning_threshold = settings.WARNING_THRESHOLD

        # Time-windowed rolling buffers for EMA smoothing.
        # A fixed *count* window behaved differently at 15 fps (browser),
        # 10 fps (CCTV) and ~3-4 fps (slow CPU inference): the same 15
        # samples could span 1 second or 5 seconds, so the gauge reacted
        # sluggishly on slow machines. A *time* window keeps smoothing
        # behavior identical regardless of input frame rate.
        self.window_sec = window_sec
        self.video_history = deque()  # (timestamp, score)
        self.audio_history = deque()  # (timestamp, score)

    def set_weights(self, video_weight: float, audio_weight: float, threshold: float):
        self.video_weight = video_weight
        self.audio_weight = audio_weight
        self.alert_threshold = threshold

    def _smooth(self, history: deque) -> float:
        """Exponential moving average over the time window (recent-weighted)."""
        scores = np.array([s for _, s in history], dtype=float)
        weights = np.exp(np.linspace(-1, 0, len(scores)))
        weights /= weights.sum()
        return float(scores @ weights)

    def _prune(self, history: deque, now: float):
        cutoff = now - self.window_sec
        while history and history[0][0] < cutoff:
            history.popleft()

    def process(self, video_result: dict, audio_result: dict) -> dict:
        now = time.time()
        v_score = video_result.get("score", 0.0)
        a_score = audio_result.get("score", 0.0)

        self.video_history.append((now, v_score))
        self.audio_history.append((now, a_score))
        self._prune(self.video_history, now)
        self._prune(self.audio_history, now)

        # Apply Exponential Moving Average (EMA) smoothing over the window
        smooth_v = self._smooth(self.video_history)

        smooth_a = a_score  # Audio updates per chunk

        # Core Late Fusion Formula
        combined_score = (smooth_v * self.video_weight) + (smooth_a * self.audio_weight)

        # Boost Mechanism: If either modality is highly confident (e.g. >0.85), boost threat level
        if smooth_v > 0.85 or smooth_a > 0.85:
            max_single = max(smooth_v, smooth_a)
            combined_score = max(combined_score, max_single * 0.90)

        combined_score = round(float(np.clip(combined_score, 0.0, 1.0)), 3)

        # Aggregate detected classes
        all_classes = list(set(video_result.get("detected_classes", []) + audio_result.get("detected_classes", [])))

        # Determine severity level
        if combined_score >= 0.80:
            severity = "CRITICAL"
        elif combined_score >= self.alert_threshold:
            severity = "HIGH"
        elif combined_score >= self.warning_threshold:
            severity = "WARNING"
        else:
            severity = "NORMAL"

        is_alert = combined_score >= self.alert_threshold

        return {
            "combined_score": combined_score,
            "video_score": round(smooth_v, 3),
            "audio_score": round(smooth_a, 3),
            "severity": severity,
            "is_alert": is_alert,
            "detected_classes": all_classes,
            "fusion_mode": "Multimodal (Late Weighted + Confidence Boost)"
        }

fusion_engine = MultimodalFusionEngine()
