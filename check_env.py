"""SafeSense environment check — run with the SAME python that runs the app.

    python check_env.py

Prints which detectors the backend will use, so a silent fallback
(missing packages -> no YOLO, no bounding boxes, weak detection)
is visible BEFORE the demo instead of during it.
"""
import importlib.util
import shutil
import sys


def has(mod):
    return importlib.util.find_spec(mod) is not None


print("Python      :", sys.version.split()[0], "->", sys.executable)
print("opencv      :", "OK" if has("cv2") else "MISSING (pip install opencv-python-headless)")
print("ultralytics :", "OK -> video_detector: yolov8 (bounding boxes ON)"
      if has("ultralytics") else "MISSING -> video_detector: opencv-fallback (motion boxes only)")
print("torch       :", "OK" if has("torch") else "MISSING (ultralytics needs it)")
print("tensorflow  :", "OK -> audio_detector: yamnet"
      if has("tensorflow") else "not installed -> audio_detector: dsp-fallback (still works)")
print("ffmpeg      :", "OK" if shutil.which("ffmpeg") else "not found (upload audio track will be skipped)")
