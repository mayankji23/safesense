"""
YAMNet-based Audio Distress Detection Pipeline for SafeSense.

Uses Google's YAMNet (pre-trained on AudioSet with 521 classes) to detect
distress sounds like screams, gunshots, glass breaking, and explosions.
Falls back to DSP-based heuristic detection if TensorFlow is not installed.

Model sources:
- YAMNet base: TensorFlow Hub (https://tfhub.dev/google/yamnet/1) — auto-downloaded
- Custom head: backend/models/yamnet_distress_head.h5 (trained via notebooks/)

Kaggle Datasets used for training:
- ESC-50: kaggle.com/datasets/mmoreaux/environmental-sound-classification-50
- Human Screaming Detection: kaggle.com/datasets/kneroma/human-screaming-detection
- Gunshot Audio: kaggle.com/datasets/emrahaydemir/gunshot-audio-dataset
- UrbanSound8K: kaggle.com/datasets/chrisfilo/urbansound8k
"""

import numpy as np
import time
import logging
import os

logger = logging.getLogger(__name__)

# YAMNet AudioSet class indices for distress-related sounds
# Reference: https://github.com/tensorflow/models/blob/master/research/audioset/yamnet/yamnet_class_map.csv
YAMNET_DISTRESS_CLASSES = {
    # Screaming / Yelling
    309: {"category": "scream", "label": "Screaming", "severity": 0.85},
    308: {"category": "scream", "label": "Yell", "severity": 0.75},
    303: {"category": "scream", "label": "Crying, sobbing", "severity": 0.65},
    310: {"category": "scream", "label": "Whimper", "severity": 0.50},
    
    # Gunshots / Firearms
    426: {"category": "gunshot", "label": "Gunshot, gunfire", "severity": 0.95},
    427: {"category": "gunshot", "label": "Machine gun", "severity": 0.95},
    
    # Explosions
    428: {"category": "explosion", "label": "Explosion", "severity": 0.95},
    429: {"category": "explosion", "label": "Burst, pop", "severity": 0.70},
    430: {"category": "explosion", "label": "Fireworks", "severity": 0.60},
    
    # Glass breaking
    441: {"category": "glass_breaking", "label": "Shatter", "severity": 0.80},
    440: {"category": "glass_breaking", "label": "Breaking", "severity": 0.75},
    
    # Sirens / Alarms
    391: {"category": "siren", "label": "Siren", "severity": 0.65},
    392: {"category": "siren", "label": "Civil defense siren", "severity": 0.70},
    393: {"category": "siren", "label": "Ambulance (siren)", "severity": 0.60},
    396: {"category": "siren", "label": "Fire engine, fire truck (siren)", "severity": 0.60},
}

# Our 5 target distress classes
DISTRESS_CATEGORIES = ["scream", "gunshot", "explosion", "glass_breaking", "siren"]

# Class order used by the fine-tuned head trained in
# notebooks/train_audio_classifier.py (CLASSES list there).
# NOTE: index 0 is 'normal' (no distress) and 'siren' is NOT a trained class —
# the inference mapping below must use THIS order, not DISTRESS_CATEGORIES.
TRAINED_HEAD_CLASSES = ["normal", "scream", "gunshot", "glass_breaking", "explosion"]
HEAD_CLASS_TO_CATEGORY = {
    "normal": None,  # no distress
    "scream": "scream",
    "gunshot": "gunshot",
    "glass_breaking": "glass_breaking",
    "explosion": "explosion",
}


class YamnetAudioDetector:
    """
    Production audio distress detection using Google's YAMNet.
    
    Detection pipeline:
    1. Resample audio to 16kHz mono (YAMNet requirement)
    2. Run YAMNet inference to get 521-class probabilities
    3. Map relevant classes to distress categories
    4. Optionally run custom fine-tuned classification head
    5. Return distress score + detected class
    """

    def __init__(self, models_dir: str = None):
        """
        Initialize the YAMNet audio detector.
        
        Args:
            models_dir: Path to directory containing custom model weights.
        """
        self.yamnet_model = None
        self.class_names = []
        self.custom_head = None
        self.model_loaded = False
        self.sample_rate = 16000

        if models_dir is None:
            models_dir = os.path.join(
                os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                "models"
            )
        self.models_dir = models_dir

        self._load_models()

    def _load_models(self):
        """Load YAMNet from TensorFlow Hub and optional custom head."""
        try:
            import tensorflow as tf
            import tensorflow_hub as hub
            import csv

            # Load pre-trained YAMNet (auto-downloads ~200 MB on first use)
            logger.info("Loading YAMNet from TensorFlow Hub...")
            self.yamnet_model = hub.load("https://tfhub.dev/google/yamnet/1")
            logger.info("✅ YAMNet model loaded successfully.")

            # Load the class name map (521 AudioSet classes)
            class_map_path = self.yamnet_model.class_map_path().numpy().decode("utf-8")
            with tf.io.gfile.GFile(class_map_path) as f:
                reader = csv.DictReader(f)
                self.class_names = [row["display_name"] for row in reader]
            logger.info(f"✅ Loaded {len(self.class_names)} YAMNet class names.")

            # Try loading custom fine-tuned distress head
            custom_head_path = os.path.join(self.models_dir, "yamnet_distress_head.h5")
            if os.path.exists(custom_head_path):
                self.custom_head = self._load_custom_head(tf, custom_head_path)

            self.model_loaded = True

        except ImportError as e:
            logger.info(f"ℹ️ TensorFlow not installed. YAMNet unavailable: {e}")
            self.model_loaded = False
        except Exception as e:
            logger.error(f"❌ Failed to load YAMNet: {e}")
            self.model_loaded = False

    def _load_custom_head(self, tf, custom_head_path):
        """
        Load the fine-tuned distress head robustly.

        The training script may have saved either a full Keras model
        (recommended: head_model.save(...)) or weights-only
        (head_model.save_weights(...)). Try the full model first, then fall
        back to rebuilding the exact training architecture and loading weights.
        """
        try:
            head = tf.keras.models.load_model(custom_head_path)
            logger.info("✅ Custom YAMNet distress head loaded (full model) from %s", custom_head_path)
            return head
        except Exception as e:
            logger.info(f"Full-model load failed ({e}); trying weights-only with rebuilt architecture...")

        try:
            from tensorflow.keras.layers import Dense, Dropout, Input
            from tensorflow.keras.models import Model
            # Architecture MUST match build_model() in notebooks/train_audio_classifier.py
            inputs = Input(shape=(1024,), name='yamnet_embedding')
            x = Dense(256, activation='relu')(inputs)
            x = Dropout(0.3)(x)
            outputs = Dense(len(TRAINED_HEAD_CLASSES), activation='softmax')(x)
            head = Model(inputs=inputs, outputs=outputs)
            head.load_weights(custom_head_path)
            logger.info("✅ Custom YAMNet distress head loaded (weights-only) from %s", custom_head_path)
            return head
        except Exception as e2:
            logger.warning(f"⚠️ Could not load custom distress head: {e2}")
            return None

    def detect(self, audio_bytes: bytes) -> dict:
        """
        Run distress detection on raw audio data.
        
        Args:
            audio_bytes: Raw PCM audio data (16-bit signed int, 16kHz mono)
            
        Returns:
            dict with keys:
                - score (float): Distress confidence 0.0 to 1.0
                - detected_classes (list[str]): Detected distress categories
                - top_class (str): Highest confidence distress class name
                - all_scores (dict): Per-category confidence scores
                - yamnet_top5 (list[dict]): Top 5 YAMNet predictions
                - latency_ms (float): Inference time in milliseconds
        """
        start_time = time.time()

        if not audio_bytes or len(audio_bytes) < 200:
            return self._empty_result(start_time)

        # Decode audio bytes to float32 waveform
        waveform = self._decode_audio(audio_bytes)
        if waveform is None or len(waveform) < 1600:  # Min ~0.1s at 16kHz
            return self._empty_result(start_time)

        if not self.model_loaded:
            return self._fallback_detect(waveform, start_time)

        # --- YAMNet Inference Pipeline ---
        try:
            import tensorflow as tf

            # Ensure waveform is float32, normalized to [-1, 1]
            waveform_tensor = tf.cast(waveform, tf.float32)

            # Run YAMNet: returns (scores, embeddings, spectrogram)
            scores, embeddings, spectrogram = self.yamnet_model(waveform_tensor)
            scores_np = scores.numpy()  # Shape: (num_frames, 521)

            # Average scores across all time frames
            mean_scores = np.mean(scores_np, axis=0)

            # Get top-5 overall predictions
            top5_indices = np.argsort(mean_scores)[-5:][::-1]
            yamnet_top5 = []
            for idx in top5_indices:
                yamnet_top5.append({
                    "class": self.class_names[idx] if idx < len(self.class_names) else f"class_{idx}",
                    "confidence": round(float(mean_scores[idx]), 4),
                    "index": int(idx),
                })

            # Map YAMNet scores to our distress categories
            category_scores = {cat: 0.0 for cat in DISTRESS_CATEGORIES}
            detected_classes = []

            for class_idx, info in YAMNET_DISTRESS_CLASSES.items():
                if class_idx < len(mean_scores):
                    class_score = float(mean_scores[class_idx])
                    cat = info["category"]
                    severity_weight = info["severity"]

                    # Weight by severity importance
                    weighted_score = class_score * severity_weight
                    category_scores[cat] = max(category_scores[cat], weighted_score)

            # Determine distress score (max across categories)
            distress_score = 0.0
            top_class = "normal"

            for cat, score in category_scores.items():
                if score > 0.15:  # Minimum threshold for detection
                    detected_classes.append(cat)
                if score > distress_score:
                    distress_score = score
                    if score > 0.15:
                        top_class = cat

            # If custom head is available, blend its prediction
            if self.custom_head is not None:
                custom_result = self._run_custom_head(embeddings.numpy())
                if custom_result is not None:
                    custom_score, custom_category = custom_result
                    # Weighted blend: 60% custom + 40% base YAMNet mapping
                    distress_score = 0.6 * custom_score + 0.4 * distress_score
                    if custom_category is not None and custom_score > 0.5:
                        top_class = custom_category
                        if custom_category not in detected_classes:
                            detected_classes.append(custom_category)

            latency_ms = round((time.time() - start_time) * 1000, 2)

            return {
                "score": round(float(np.clip(distress_score, 0.0, 1.0)), 3),
                "detected_classes": list(set(detected_classes)),
                "top_class": top_class,
                "all_scores": {k: round(v, 3) for k, v in category_scores.items()},
                "yamnet_top5": yamnet_top5,
                "latency_ms": latency_ms,
            }

        except Exception as e:
            logger.error(f"YAMNet inference error: {e}")
            return self._fallback_detect(waveform, start_time)

    def _decode_audio(self, audio_bytes: bytes) -> np.ndarray | None:
        """Decode raw audio bytes to float32 waveform normalized to [-1, 1]."""
        try:
            # Try 16-bit signed PCM (most common from browser MediaRecorder)
            samples = np.frombuffer(audio_bytes, dtype=np.int16).astype(np.float32)
            samples = samples / 32768.0  # Normalize to [-1, 1]
            return samples
        except Exception:
            try:
                # Try float32 directly
                samples = np.frombuffer(audio_bytes, dtype=np.float32)
                return samples
            except Exception:
                logger.debug("Could not decode audio bytes")
                return None

    def _run_custom_head(self, embeddings: np.ndarray) -> tuple | None:
        """
        Run the custom fine-tuned classification head on YAMNet embeddings.

        Args:
            embeddings: YAMNet embeddings array, shape (num_frames, 1024)

        Returns:
            tuple of (distress_score, distress_category_or_None).
            When the head predicts 'normal', the distress contribution is the
            inverse confidence and the category is None (no distress label).
        """
        try:
            # Average embeddings across time frames
            mean_embedding = np.mean(embeddings, axis=0, keepdims=True)  # (1, 1024)

            # Run custom head
            predictions = self.custom_head.predict(mean_embedding, verbose=0)
            class_idx = int(np.argmax(predictions[0]))
            confidence = float(predictions[0][class_idx])

            # Use the TRAINED class order, NOT DISTRESS_CATEGORIES
            # (index 0 is 'normal'; 'siren' was never a trained class)
            class_name = TRAINED_HEAD_CLASSES[class_idx] if class_idx < len(TRAINED_HEAD_CLASSES) else "unknown"
            category = HEAD_CLASS_TO_CATEGORY.get(class_name)

            if category is None:
                # Head predicts 'normal': distress contribution is inverse confidence
                return ((1.0 - confidence) * 0.5, None)
            return (confidence, category)

        except Exception as e:
            logger.debug(f"Custom head inference error: {e}")
            return None

    def _fallback_detect(self, waveform: np.ndarray, start_time: float) -> dict:
        """DSP-based heuristic fallback when TensorFlow is not available."""
        # Root Mean Square (RMS) volume
        rms = float(np.sqrt(np.mean(waveform**2) + 1e-8))

        # Zero Crossing Rate (ZCR)
        zcr = float(np.mean(np.abs(np.diff(np.sign(waveform)))) / 2.0)

        # FFT spectral analysis
        fft_vals = np.abs(np.fft.rfft(waveform))
        fft_freqs = np.fft.rfftfreq(len(waveform), 1.0 / self.sample_rate)

        # Scream frequency band ratio (1000-4000 Hz)
        scream_band = np.sum(fft_vals[(fft_freqs >= 1000) & (fft_freqs <= 4000)])
        total_energy = np.sum(fft_vals) + 1e-8
        scream_ratio = float(scream_band / total_energy)

        # Crest factor for impulsive sounds (gunshots/explosions)
        peak = float(np.max(np.abs(waveform)))
        crest_factor = peak / (rms + 1e-6)

        distress_score = 0.05
        detected_classes = []
        top_class = "normal"

        # Scream detection
        if rms > 0.08 and scream_ratio > 0.35 and zcr > 0.10:
            distress_score = float(np.clip(0.50 + (scream_ratio * 0.8), 0.65, 0.96))
            detected_classes.append("scream")
            top_class = "scream"

        # Gunshot/Explosion detection
        elif rms > 0.30 and crest_factor > 6.0:
            distress_score = 0.91
            detected_classes.append("gunshot")
            top_class = "gunshot"

        # Glass breaking detection
        elif rms > 0.05 and zcr > 0.40:
            distress_score = 0.74
            detected_classes.append("glass_breaking")
            top_class = "glass_breaking"

        elif rms > 0.03:
            distress_score = float(np.clip(rms * 3.0, 0.05, 0.45))

        latency_ms = round((time.time() - start_time) * 1000, 2)

        return {
            "score": round(distress_score, 3),
            "detected_classes": detected_classes,
            "top_class": top_class,
            "all_scores": {},
            "yamnet_top5": [],
            "latency_ms": latency_ms,
        }

    def _empty_result(self, start_time: float) -> dict:
        """Return an empty result for invalid audio."""
        return {
            "score": 0.0,
            "detected_classes": [],
            "top_class": "normal",
            "all_scores": {},
            "yamnet_top5": [],
            "latency_ms": round((time.time() - start_time) * 1000, 2),
        }
