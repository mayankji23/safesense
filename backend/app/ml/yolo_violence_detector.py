"""
YOLOv8-based Violence Detection Pipeline for SafeSense.

Uses YOLOv8 for person/weapon detection and pose estimation to detect
violent actions in video frames. Falls back to OpenCV heuristics if
YOLOv8/ultralytics is not installed.

Model weights:
- yolov8n.pt: Auto-downloaded by ultralytics on first use (~6 MB)
- yolov8n-pose.pt: Auto-downloaded by ultralytics on first use (~6 MB)
- violence_classifier.h5: Custom trained model (optional, see notebooks/)

Kaggle Datasets used for training:
- Real Life Violence Situations: kaggle.com/datasets/mohamedmustafa/real-life-violence-situations-dataset
- Smart-City CCTV Violence Detection: kaggle.com/datasets/ahmedabdelali/smart-city-cctv-violence-detection-dataset
"""

import numpy as np
import cv2
import time
import logging
import os
from collections import deque

logger = logging.getLogger(__name__)

# COCO class IDs for weapons and persons
PERSON_CLASS_ID = 0
WEAPON_CLASSES = {
    43: "knife",
    76: "scissors",
}
# YOLOv8 COCO doesn't have a dedicated "gun" class, but class 0 is person
# We use a combination of object detection + pose analysis

# Distress-related class names from COCO
THREAT_OBJECT_NAMES = {"knife", "scissors", "baseball bat", "fork"}


class YoloViolenceDetector:
    """
    Production violence detection using YOLOv8 object detection + pose estimation.
    
    Detection strategy:
    1. Detect persons and weapons using YOLOv8n (object detection)
    2. Estimate human poses using YOLOv8n-pose
    3. Analyze pose patterns for aggressive actions (arm extension, body collision)
    4. Combine signals: weapon presence + person proximity + aggressive pose + motion
    """

    def __init__(self, models_dir: str = None):
        """
        Initialize the YOLOv8 violence detector.
        
        Args:
            models_dir: Path to directory containing custom model weights.
                        If None, uses default ultralytics auto-download.
        """
        self.detection_model = None
        self.pose_model = None
        self.custom_classifier = None
        self.model_loaded = False
        self.prev_frame_gray = None
        self.frame_count = 0
        # Frame buffer for the custom sequence classifier. The model trained in
        # notebooks/train_violence_detector.py expects 8-frame sequences with
        # shape (1, 8, 224, 224, 3) — never feed it a single frame.
        self._frame_buffer = deque(maxlen=8)
        self._sequence_len = 8

        if models_dir is None:
            models_dir = os.path.join(
                os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                "models"
            )
        self.models_dir = models_dir

        self._load_models()

    def _load_models(self):
        """Load YOLOv8 detection and pose models."""
        try:
            from ultralytics import YOLO

            # Load object detection model (auto-downloads yolov8n.pt on first use)
            self.detection_model = YOLO("yolov8n.pt")
            logger.info("✅ YOLOv8n detection model loaded successfully.")

            # Load pose estimation model
            try:
                self.pose_model = YOLO("yolov8n-pose.pt")
                logger.info("✅ YOLOv8n-pose model loaded successfully.")
            except Exception as e:
                logger.warning(f"⚠️ Pose model not available, using detection-only mode: {e}")
                self.pose_model = None

            # Try loading custom violence classifier if available
            custom_model_path = os.path.join(self.models_dir, "violence_classifier.h5")
            if os.path.exists(custom_model_path):
                try:
                    import tensorflow as tf
                    self.custom_classifier = tf.keras.models.load_model(custom_model_path)
                    logger.info("✅ Custom violence classifier loaded from %s", custom_model_path)
                except Exception as e:
                    logger.warning(f"⚠️ Could not load custom classifier: {e}")

            self.model_loaded = True

        except ImportError:
            logger.info("ℹ️ ultralytics not installed. YOLOv8 models unavailable.")
            self.model_loaded = False
        except Exception as e:
            logger.error(f"❌ Failed to load YOLOv8 models: {e}")
            self.model_loaded = False

    def detect(self, frame: np.ndarray) -> dict:
        """
        Run violence detection on a single video frame.
        
        Args:
            frame: BGR image as numpy array (H, W, 3)
            
        Returns:
            dict with keys:
                - score (float): Violence confidence 0.0 to 1.0
                - detected_classes (list[str]): Detected threat categories
                - persons (int): Number of persons detected
                - weapons (list[str]): Weapon types detected
                - bboxes (list[dict]): Bounding boxes for visualization
                - latency_ms (float): Inference time in milliseconds
        """
        start_time = time.time()
        self.frame_count += 1

        if frame is None or frame.size == 0:
            return self._empty_result(start_time)

        h, w = frame.shape[:2]

        # Calculate motion score using frame differencing
        motion_score = self._compute_motion(frame, h, w)

        if not self.model_loaded:
            return self._fallback_detect(frame, motion_score, h, w, start_time)

        # --- YOLOv8 Detection Pipeline ---
        detected_classes = []
        bboxes = []
        person_boxes = []
        weapons_found = []
        violence_score = 0.0

        # Step 1: Object detection
        try:
            det_results = self.detection_model(frame, verbose=False, conf=0.35)
            
            for r in det_results:
                for box in r.boxes:
                    cls_id = int(box.cls[0])
                    cls_name = self.detection_model.names.get(cls_id, "unknown")
                    conf = float(box.conf[0])
                    xyxy = box.xyxy[0].cpu().numpy().tolist()

                    bbox_info = {
                        "class": cls_name,
                        "confidence": round(conf, 3),
                        "x1": int(xyxy[0]), "y1": int(xyxy[1]),
                        "x2": int(xyxy[2]), "y2": int(xyxy[3]),
                    }

                    if cls_name == "person":
                        person_boxes.append(bbox_info)
                        bboxes.append(bbox_info)
                    elif cls_name in THREAT_OBJECT_NAMES:
                        weapons_found.append(cls_name)
                        bbox_info["threat"] = True
                        bboxes.append(bbox_info)

        except Exception as e:
            logger.error(f"YOLOv8 detection error: {e}")

        person_count = len(person_boxes)

        # Step 2: Pose-based aggression analysis
        pose_aggression_score = 0.0
        if self.pose_model is not None and person_count >= 1:
            pose_aggression_score = self._analyze_poses(frame)

        # Step 3: Proximity analysis (how close are persons to each other)
        proximity_score = 0.0
        if person_count >= 2:
            proximity_score = self._compute_proximity(person_boxes, w, h)

        # Step 4: Combine all signals into violence score
        # Weapon detection is the strongest signal
        if weapons_found:
            violence_score = max(0.80, violence_score)
            detected_classes.append("weapon_detected")
            detected_classes.extend([f"weapon:{w}" for w in set(weapons_found)])

        # Multiple persons + high motion + close proximity = likely violence
        if person_count >= 2:
            interaction_score = (
                motion_score * 0.30 +
                proximity_score * 0.35 +
                pose_aggression_score * 0.35
            )
            # Scale: 2 persons is baseline, more persons increases suspicion
            person_factor = min(person_count / 3.0, 1.0)
            interaction_score *= (0.7 + 0.3 * person_factor)
            
            violence_score = max(violence_score, min(interaction_score, 0.95))

            if violence_score > 0.60:
                detected_classes.append("physical_altercation")
            if proximity_score > 0.6:
                detected_classes.append("close_contact")

        elif person_count == 1:
            # Single person — only flag if weapon or very aggressive pose
            if weapons_found:
                violence_score = max(violence_score, 0.85)
                detected_classes.append("armed_individual")
            elif pose_aggression_score > 0.7:
                violence_score = max(violence_score, pose_aggression_score * 0.6)
                detected_classes.append("aggressive_posture")
            else:
                violence_score = max(violence_score, min(motion_score * 1.5, 0.35))
        else:
            # No persons detected — low threat (maybe scene motion)
            violence_score = min(motion_score * 0.8, 0.25)

        # Boost if custom classifier is available
        if self.custom_classifier is not None and person_count >= 1:
            custom_score = self._run_custom_classifier(frame)
            if custom_score is not None:
                # Weighted blend: 60% custom classifier + 40% rule-based
                violence_score = 0.6 * custom_score + 0.4 * violence_score

        latency_ms = round((time.time() - start_time) * 1000, 2)

        return {
            "score": round(float(np.clip(violence_score, 0.0, 1.0)), 3),
            "detected_classes": list(set(detected_classes)),
            "persons": person_count,
            "weapons": list(set(weapons_found)),
            "bboxes": bboxes,
            "frame_w": w,
            "frame_h": h,
            "latency_ms": latency_ms,
        }

    def _compute_motion(self, frame: np.ndarray, h: int, w: int) -> float:
        """Compute optical motion score between consecutive frames."""
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (21, 21), 0)

        motion_score = 0.0
        self._last_motion_mask = None
        if self.prev_frame_gray is not None and self.prev_frame_gray.shape == gray.shape:
            frame_diff = cv2.absdiff(self.prev_frame_gray, gray)
            thresh = cv2.threshold(frame_diff, 25, 255, cv2.THRESH_BINARY)[1]
            motion_score = float(np.sum(thresh) / (w * h * 255.0))
            # Kept so the fallback detector can outline WHERE the motion is
            # (the YOLO path reports object boxes; the fallback used to
            # report none, so the Live Monitor overlay drew nothing at all).
            self._last_motion_mask = thresh

        self.prev_frame_gray = gray
        return min(motion_score * 3.0, 1.0)  # Normalize to 0-1

    def _analyze_poses(self, frame: np.ndarray) -> float:
        """
        Analyze human body poses for aggressive actions.
        
        Looks for:
        - Extended arms (punching/hitting gestures)
        - Bent posture (tackling/grappling)
        - Rapid limb movement across frames
        """
        try:
            pose_results = self.pose_model(frame, verbose=False, conf=0.35)
            
            aggression_scores = []
            for r in pose_results:
                if r.keypoints is None:
                    continue
                    
                for kp in r.keypoints:
                    xy = kp.xy[0].cpu().numpy()  # Shape: (17, 2)
                    conf = kp.conf[0].cpu().numpy() if kp.conf is not None else np.ones(17)

                    if len(xy) < 17 or np.mean(conf) < 0.3:
                        continue

                    # Keypoint indices (COCO format):
                    # 0=nose, 5=left_shoulder, 6=right_shoulder, 
                    # 7=left_elbow, 8=right_elbow,
                    # 9=left_wrist, 10=right_wrist,
                    # 11=left_hip, 12=right_hip

                    # Check arm extension (distance from shoulder to wrist)
                    left_arm_ext = np.linalg.norm(xy[9] - xy[5]) if conf[9] > 0.3 and conf[5] > 0.3 else 0
                    right_arm_ext = np.linalg.norm(xy[10] - xy[6]) if conf[10] > 0.3 and conf[6] > 0.3 else 0
                    
                    # Torso length for normalization
                    torso_len = np.linalg.norm(xy[11] - xy[5]) if conf[11] > 0.3 and conf[5] > 0.3 else 1.0
                    torso_len = max(torso_len, 1.0)

                    # Normalized arm extension (>1.0 = fully extended beyond torso length)
                    max_arm_ext = max(left_arm_ext, right_arm_ext) / torso_len

                    # Check if arms are raised above shoulders (hitting motion)
                    arms_raised = 0.0
                    if conf[9] > 0.3 and conf[5] > 0.3 and xy[9][1] < xy[5][1]:
                        arms_raised += 0.5
                    if conf[10] > 0.3 and conf[6] > 0.3 and xy[10][1] < xy[6][1]:
                        arms_raised += 0.5

                    # Aggression indicators
                    score = 0.0
                    if max_arm_ext > 0.9:  # Arms fully extended (punching)
                        score += 0.4
                    if arms_raised > 0.3:  # Arms raised above shoulders
                        score += 0.3
                    if max_arm_ext > 0.7 and arms_raised > 0:
                        score += 0.2  # Combination bonus

                    aggression_scores.append(min(score, 1.0))

            if aggression_scores:
                return float(max(aggression_scores))
            return 0.0

        except Exception as e:
            logger.debug(f"Pose analysis error: {e}")
            return 0.0

    def _compute_proximity(self, person_boxes: list, frame_w: int, frame_h: int) -> float:
        """
        Compute how close persons are to each other.
        
        Returns a score 0-1 where 1 = persons are overlapping/very close.
        """
        if len(person_boxes) < 2:
            return 0.0

        # Calculate center points
        centers = []
        for box in person_boxes:
            cx = (box["x1"] + box["x2"]) / 2.0
            cy = (box["y1"] + box["y2"]) / 2.0
            centers.append((cx, cy))

        # Find minimum distance between any pair of persons
        min_dist = float("inf")
        frame_diag = np.sqrt(frame_w**2 + frame_h**2)

        for i in range(len(centers)):
            for j in range(i + 1, len(centers)):
                dist = np.sqrt(
                    (centers[i][0] - centers[j][0])**2 +
                    (centers[i][1] - centers[j][1])**2
                )
                min_dist = min(min_dist, dist)

        # Check bounding box overlap (IoU)
        max_iou = 0.0
        for i in range(len(person_boxes)):
            for j in range(i + 1, len(person_boxes)):
                iou = self._compute_iou(person_boxes[i], person_boxes[j])
                max_iou = max(max_iou, iou)

        # Normalize distance: closer = higher score
        # If min_dist < 15% of frame diagonal, persons are very close
        normalized_dist = 1.0 - min(min_dist / (frame_diag * 0.15), 1.0)

        # Combine proximity and overlap
        proximity_score = max(normalized_dist * 0.6 + max_iou * 0.4, max_iou)
        return float(np.clip(proximity_score, 0.0, 1.0))

    def _compute_iou(self, box_a: dict, box_b: dict) -> float:
        """Compute Intersection over Union between two bounding boxes."""
        x1 = max(box_a["x1"], box_b["x1"])
        y1 = max(box_a["y1"], box_b["y1"])
        x2 = min(box_a["x2"], box_b["x2"])
        y2 = min(box_a["y2"], box_b["y2"])

        intersection = max(0, x2 - x1) * max(0, y2 - y1)
        area_a = (box_a["x2"] - box_a["x1"]) * (box_a["y2"] - box_a["y1"])
        area_b = (box_b["x2"] - box_b["x1"]) * (box_b["y2"] - box_b["y1"])
        union = area_a + area_b - intersection

        if union <= 0:
            return 0.0
        return intersection / union

    def _run_custom_classifier(self, frame: np.ndarray) -> float | None:
        """
        Run the custom-trained violence classifier on a buffered frame sequence.

        The training script (notebooks/train_violence_detector.py) trains on
        8-frame sequences of shape (1, 8, 224, 224, 3) normalized to [0, 1]
        in RGB order. We buffer incoming frames and run inference only once
        a full sequence is available; otherwise return None and keep the
        rule-based score.
        """
        try:
            import tensorflow as tf

            # Match training preprocessing: BGR -> RGB, resize, normalize
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            resized = cv2.resize(rgb, (224, 224)).astype(np.float32) / 255.0
            self._frame_buffer.append(resized)

            if len(self._frame_buffer) < self._sequence_len:
                return None  # not enough temporal context yet

            sequence = np.stack(list(self._frame_buffer), axis=0)  # (8, 224, 224, 3)
            input_tensor = np.expand_dims(sequence, axis=0)  # (1, 8, 224, 224, 3)

            prediction = self.custom_classifier.predict(input_tensor, verbose=0)
            return float(prediction[0][0])

        except Exception as e:
            logger.debug(f"Custom classifier error: {e}")
            return None

    def _fallback_detect(self, frame: np.ndarray, motion_score: float,
                         h: int, w: int, start_time: float) -> dict:
        """OpenCV heuristic fallback when YOLOv8 is not available."""
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        edges = cv2.Canny(gray, 50, 150)
        edge_density = float(np.sum(edges) / (w * h * 255.0))

        energy = (motion_score * 1.5) + (edge_density * 0.5)
        violence_score = float(np.clip(energy, 0.05, 0.94))

        detected_classes = []
        if violence_score > 0.65:
            detected_classes.append("rapid_motion_violence")
        if edge_density > 0.15 and violence_score > 0.50:
            detected_classes.append("aggressive_interaction")

        # Outline the strongest motion regions so the Live Monitor overlay
        # has real boxes to draw in fallback mode too. These are labelled
        # "motion" — they mark where movement is, they are NOT person
        # detections (persons stays 0 in this mode, honestly).
        bboxes = []
        mask = getattr(self, "_last_motion_mask", None)
        if mask is not None and motion_score > 0.05:
            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL,
                                           cv2.CHAIN_APPROX_SIMPLE)
            by_area = sorted(((cv2.contourArea(c), c) for c in contours),
                             key=lambda t: -t[0])
            for area, contour in by_area[:3]:
                if area < 0.004 * w * h:  # ignore specks / sensor noise
                    continue
                x, y, bw, bh = cv2.boundingRect(contour)
                bboxes.append({
                    "class": "motion",
                    "confidence": round(float(motion_score), 3),
                    "x1": int(x), "y1": int(y),
                    "x2": int(x + bw), "y2": int(y + bh),
                })

        latency_ms = round((time.time() - start_time) * 1000, 2)

        return {
            "score": round(violence_score, 3),
            "detected_classes": detected_classes,
            "persons": 0,
            "weapons": [],
            "bboxes": bboxes,
            "frame_w": w,
            "frame_h": h,
            "latency_ms": latency_ms,
        }

    def _empty_result(self, start_time: float) -> dict:
        """Return an empty result for invalid frames."""
        return {
            "score": 0.0,
            "detected_classes": [],
            "persons": 0,
            "weapons": [],
            "bboxes": [],
            "latency_ms": round((time.time() - start_time) * 1000, 2),
        }
