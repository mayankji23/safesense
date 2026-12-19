"""
Offline file analysis endpoint.

Correctly handles uploaded media files:
- Video (mp4/avi/mov/mkv/webm): frames are sampled with cv2.VideoCapture and
  run through the video detector; the audio track is demuxed with ffmpeg to
  16kHz mono PCM and run through the audio detector.
- Audio (wav/mp3/ogg/m4a/flac): converted with ffmpeg to 16kHz mono PCM first.

Previously this endpoint fed raw container bytes to the detectors, which
silently produced meaningless scores. That is fixed here.
"""
from fastapi import APIRouter, UploadFile, File, HTTPException, Depends
import asyncio
import base64
import os
import shutil
import subprocess
import tempfile
import time

import cv2
import numpy as np

from app.services.video_detector import video_detector
from app.services.audio_detector import audio_detector
from app.services.fusion_engine import MultimodalFusionEngine
from app.services.alert_service import alert_service
from app.models.alert import AlertCreate
from app.routes.auth import get_current_user

router = APIRouter(prefix="/upload", tags=["File Analysis"])

MAX_UPLOAD_SIZE = 200 * 1024 * 1024  # 200 MB
MAX_SAMPLED_FRAMES = 30

VIDEO_SUFFIXES = {".mp4", ".avi", ".mov", ".mkv", ".webm"}
AUDIO_SUFFIXES = {".mp3", ".wav", ".ogg", ".m4a", ".flac"}


def _sample_video_frames(video_path: str, max_frames: int = MAX_SAMPLED_FRAMES):
    """Sample evenly-spaced frames from a video file.

    Returns (frames, fps) where frames is a list of (timestamp_sec, bgr_frame).
    """
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return [], 0.0
    try:
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0

        if total <= 0:
            # Container didn't report frame count: read sequentially
            out = []
            while len(out) < max_frames:
                ret, frame = cap.read()
                if not ret:
                    break
                out.append((len(out) / fps, frame))
            return out, fps

        n = min(max_frames, total)
        indices = np.linspace(0, total - 1, n, dtype=int)
        out = []
        for idx in indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(idx))
            ret, frame = cap.read()
            if not ret:
                continue
            out.append((float(idx) / fps, frame))
        return out, fps
    finally:
        cap.release()


def _extract_pcm16_mono(media_path: str):
    """Demux/convert any media file to raw 16-bit 16kHz mono PCM bytes.

    Returns (pcm_bytes_or_None, note_or_None). Requires ffmpeg (present in
    the Docker image; install locally with your system package manager).
    """
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None, "ffmpeg not available — audio track skipped"

    fd, wav_path = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    try:
        proc = subprocess.run(
            [ffmpeg, "-y", "-v", "error", "-i", media_path,
             "-ac", "1", "-ar", "16000", "-f", "wav", wav_path],
            check=False, timeout=180, capture_output=True, text=True,
        )
        if proc.returncode != 0:
            err = (proc.stderr or "").strip()
            if "does not contain any stream" in err:
                return None, "no audio track found in file"
            detail = err.splitlines()[-1] if err else f"ffmpeg exit {proc.returncode}"
            return None, f"audio extraction failed: {detail}"
        with open(wav_path, "rb") as f:
            data = f.read()
        if len(data) <= 44:
            return None, "no audio track found in file"
        return data[44:], None  # strip 44-byte WAV header -> raw PCM16
    except subprocess.TimeoutExpired:
        return None, "audio extraction timed out"
    except Exception as e:
        return None, f"audio extraction failed: {e}"
    finally:
        try:
            os.unlink(wav_path)
        except OSError:
            pass


def _analyze_file_sync(tmp_path: str, content_type: str, suffix: str) -> dict:
    """Blocking analysis body — always run inside asyncio.to_thread()."""
    is_video = "video" in content_type or suffix in VIDEO_SUFFIXES
    is_audio = "audio" in content_type or suffix in AUDIO_SUFFIXES

    if not (is_video or is_audio):
        raise ValueError(
            f"Unsupported file type '{suffix or content_type}'. "
            f"Upload a video ({sorted(VIDEO_SUFFIXES)}) or audio ({sorted(AUDIO_SUFFIXES)}) file."
        )

    video_scores = []
    detected_classes = set()
    max_persons = 0
    timeline = []
    thumb_b64 = None
    audio_note = None

    if is_video:
        frames, fps = _sample_video_frames(tmp_path)
        if not frames:
            raise ValueError("Could not decode any frames from the video file.")

        for i, (t, frame) in enumerate(frames):
            ok, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
            if not ok:
                continue
            v = video_detector.process_frame(jpg.tobytes())
            score = float(v.get("score", 0.0))
            video_scores.append(score)
            timeline.append({"t": round(t, 2), "video_score": round(score, 3)})
            detected_classes.update(v.get("detected_classes", []))
            max_persons = max(max_persons, int(v.get("persons", 0)))
            if i == 0:
                thumb_b64 = "data:image/jpeg;base64," + base64.b64encode(jpg.tobytes()).decode("utf-8")

        pcm16, audio_note = _extract_pcm16_mono(tmp_path)
    else:
        pcm16, audio_note = _extract_pcm16_mono(tmp_path)

    if pcm16:
        audio_result = audio_detector.process_audio_buffer(pcm16)
    else:
        audio_result = {"score": 0.0, "detected_classes": [], "latency_ms": 0,
                        "top_class": "normal", "note": audio_note}

    video_result = {
        "score": max(video_scores) if video_scores else 0.0,
        "detected_classes": sorted(detected_classes),
        "persons": max_persons,
    }

    # Fresh fusion instance per upload so the live stream's rolling
    # EMA buffers are not polluted by offline analysis (and vice versa).
    fusion = MultimodalFusionEngine()
    fusion_res = fusion.process(video_result, audio_result)

    return {
        "video_result": video_result,
        "audio_result": {k: audio_result.get(k) for k in
                         ("score", "detected_classes", "top_class", "latency_ms", "note")
                         if k in audio_result},
        "fusion": fusion_res,
        "frames_analyzed": len(video_scores),
        "mean_video_score": round(float(np.mean(video_scores)), 3) if video_scores else 0.0,
        "timeline": timeline,
        "thumbnail": thumb_b64,
        "audio_note": audio_note,
    }


@router.post("/analyze")
async def analyze_file(
    file: UploadFile = File(...),
    user: dict = Depends(get_current_user),
):
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="No file uploaded.")
    if len(content) > MAX_UPLOAD_SIZE:
        raise HTTPException(
            status_code=413,
            detail=f"File too large ({len(content)//1024//1024} MB). Max {MAX_UPLOAD_SIZE//1024//1024} MB.",
        )

    file_name = file.filename or "upload.bin"
    content_type = file.content_type or ""
    suffix = os.path.splitext(file_name)[1].lower()

    fd, tmp_path = tempfile.mkstemp(suffix=suffix or ".bin")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(content)

        start_time = time.time()
        try:
            result = await asyncio.to_thread(_analyze_file_sync, tmp_path, content_type, suffix)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        total_time = round((time.time() - start_time) * 1000, 2)
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass

    fusion_res = result["fusion"]

    # Create alert record if threat detected
    alert_record = None
    if fusion_res["is_alert"]:
        alert_in = AlertCreate(
            type="video" if result["frames_analyzed"] else "audio",
            source=f"File Upload: {file_name}",
            video_score=fusion_res["video_score"],
            audio_score=fusion_res["audio_score"],
            combined_score=fusion_res["combined_score"],
            detected_classes=fusion_res["detected_classes"],
            severity=fusion_res["severity"],
            notes=(f"Processed uploaded file '{file_name}' "
                   f"({round(len(content)/1024, 1)} KB, "
                   f"{result['frames_analyzed']} frames analyzed)."),
            thumbnail_base64=result["thumbnail"],
        )
        alert_record = await alert_service.create_alert(alert_in)

    return {
        "file_name": file_name,
        "file_size_kb": round(len(content) / 1024, 2),
        "processed_time_ms": total_time,
        "frames_analyzed": result["frames_analyzed"],
        "mean_video_score": result["mean_video_score"],
        "audio_note": result["audio_note"],
        "threat_timeline": result["timeline"],
        "analysis": {
            "combined_score": fusion_res["combined_score"],
            "video_score": fusion_res["video_score"],
            "audio_score": fusion_res["audio_score"],
            "severity": fusion_res["severity"],
            "is_alert": fusion_res["is_alert"],
            "detected_classes": fusion_res["detected_classes"],
        },
        "alert_generated": alert_record.id if alert_record else None,
    }
