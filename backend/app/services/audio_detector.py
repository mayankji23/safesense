import numpy as np
import math
import time
import logging

logger = logging.getLogger(__name__)


class AudioDistressDetector:
    """
    Audio distress detection service.
    
    Uses YAMNet-based classification (521 AudioSet classes mapped to distress categories)
    as primary engine. Falls back to DSP-based heuristic pipeline if TensorFlow is not installed.
    
    The ML module (backend/app/ml/yamnet_audio_detector.py) handles:
    - Pre-trained YAMNet inference (521 audio event classes)
    - Mapping to 5 distress categories: scream, gunshot, explosion, glass_breaking, siren
    - Custom fine-tuned classification head (if trained model weights are available)
    """

    def __init__(self):
        self.ml_detector = None
        self.model_loaded = False
        self.sample_rate = 16000
        self.last_latency_ms = None
        self._initialized = False
        # NOTE: heavy model loading is deferred to the first request
        # (_ensure_initialized) so server startup never blocks on the
        # ~200MB YAMNet download.

    @property
    def status(self) -> str:
        """Honest load state for /health and analytics."""
        if not self._initialized:
            return "pending (loads on first request)"
        return "yamnet" if self.model_loaded else "dsp-fallback"

    def _ensure_initialized(self):
        if self._initialized:
            return
        self._initialized = True
        self._init_detector()

    def _init_detector(self):
        """Initialize the detection pipeline — try ML module first, then fallback."""
        try:
            from app.ml.yamnet_audio_detector import YamnetAudioDetector
            self.ml_detector = YamnetAudioDetector()
            self.model_loaded = self.ml_detector.model_loaded
            if self.model_loaded:
                logger.info("✅ Using YAMNet ML pipeline for audio distress detection.")
            else:
                logger.info("ℹ️ YAMNet not available. ML module loaded with DSP fallback.")
        except Exception as e:
            logger.info(f"ℹ️ ML module not available, using DSP fallback: {e}")
            self.model_loaded = False

    def process_audio_buffer(self, audio_data: bytes) -> dict:
        """
        Analyzes audio data for distress sounds.
        
        Args:
            audio_data: Raw PCM audio bytes (16-bit signed int, 16kHz mono)
            
        Returns:
            dict with keys: score, detected_classes, latency_ms
            (plus top_class, all_scores, yamnet_top5 when ML module is active)
        """
        self._ensure_initialized()
        start_time = time.time()

        if not audio_data:
            result = {"score": 0.0, "detected_classes": [], "latency_ms": 0}
            self.last_latency_ms = result["latency_ms"]
            return result

        # Use ML module if available
        if self.ml_detector is not None:
            result = self.ml_detector.detect(audio_data)
            self.last_latency_ms = result.get("latency_ms")
            return result

        result = self._fallback_result(audio_data, start_time)
        self.last_latency_ms = result.get("latency_ms")
        return result

    def _fallback_result(self, audio_data: bytes, start_time: float) -> dict:
        """DSP-based heuristic fallback when TensorFlow is not available."""
        # --- DSP Fallback Heuristic ---
        try:
            # Decode PCM 16-bit or Float32 array
            samples = np.frombuffer(audio_data, dtype=np.int16).astype(np.float32) / 32768.0
        except Exception:
            samples = np.zeros(1600, dtype=np.float32)

        if len(samples) < 100:
            return {"score": 0.0, "detected_classes": [], "latency_ms": 0}

        # Calculate Root Mean Square (RMS) volume level
        rms = np.sqrt(np.mean(samples**2) + 1e-8)
        
        # Zero Crossing Rate (ZCR)
        zcr = np.mean(np.abs(np.diff(np.sign(samples)))) / 2.0

        # Fast Fourier Transform (FFT) for spectral frequency distribution
        fft_vals = np.abs(np.fft.rfft(samples))
        fft_freqs = np.fft.rfftfreq(len(samples), 1.0 / self.sample_rate)

        # High Frequency Energy (Screams operate in 1000Hz - 4000Hz range with high energy)
        scream_band = np.sum(fft_vals[(fft_freqs >= 1000) & (fft_freqs <= 4000)])
        total_energy = np.sum(fft_vals) + 1e-8
        scream_ratio = scream_band / total_energy

        # Gunshot/Explosion detection: sudden sharp energy spike (high RMS + high peak to average ratio)
        peak = np.max(np.abs(samples))
        crest_factor = peak / (rms + 1e-6)

        distress_score = 0.05
        detected_classes = []

        # Scream detection rule
        if rms > 0.08 and scream_ratio > 0.35 and zcr > 0.10:
            distress_score = float(np.clip(0.50 + (scream_ratio * 0.8), 0.65, 0.96))
            detected_classes.append("scream_detected")

        # Gunshot/Explosion rule
        elif rms > 0.30 and crest_factor > 6.0:
            distress_score = 0.91
            detected_classes.append("gunshot_or_explosion")

        # Glass breaking rule (High frequencies > 5000Hz)
        elif rms > 0.05 and zcr > 0.40:
            distress_score = 0.74
            detected_classes.append("glass_breaking")

        elif rms > 0.03:
            distress_score = float(np.clip(rms * 3.0, 0.05, 0.45))

        latency_ms = round((time.time() - start_time) * 1000, 2)

        return {
            "score": round(float(distress_score), 3),
            "detected_classes": list(set(detected_classes)),
            "latency_ms": latency_ms
        }


audio_detector = AudioDistressDetector()
