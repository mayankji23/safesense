# SafeSense architecture

How the system is actually put together, based on the code in this repo.
SafeSense is a final-year student prototype (LTCE Mumbai), not a certified
safety system. The vision and audio models are pretrained — YOLOv8 /
YOLOv8-pose (COCO) and YAMNet (AudioSet). There is no custom-trained
classifier in the running system and no measured accuracy figure; the
team's own work is the heuristic scoring on top of those models and the
multimodal fusion engine. See the README's limitations section.

## Components

```text
frontend/                     Vanilla HTML/CSS/JS, no build step.
  index/dashboard/monitor/    Served by the backend itself as static files
  upload/alerts/safety/       under /app (FastAPI StaticFiles mount in
  settings/login pages        backend/app/main.py), so one process serves
  js/ (app, auth, stream,     both the UI and the API on port 8000.
       cctv, upload helpers,
       alerts, dashboard,
       safety, lang)

backend/
  run.py                      Entry point: uvicorn app.main:app on
                              0.0.0.0:8000 (reload=True; dev server).
  app/main.py                 FastAPI app, CORS, router wiring,
                              GET / and GET /health, static /app mount.
  app/config.py               Settings; reads SECRET_KEY, MONGODB_URL,
                              CORS_ORIGINS from the environment at import
                              time. Fusion defaults live here too
                              (weights 0.6/0.4, thresholds 0.45/0.70).
  app/database.py             MongoDB (Motor) connection attempt with
                              in-memory fallback; demo seed data.
  app/routes/
    auth.py                   Signup/login, JWT issue/verify,
                              get_current_user dependency.
    alerts.py                 List / create / resolve alerts.
    analytics.py              Aggregate counts over stored alerts.
    upload.py                 Offline analysis of an uploaded file.
    stream.py                 WebSocket /ws/stream (browser webcam/mic),
                              WebSocket /ws/cctv (camera control),
                              GET /api/cameras.
    safety.py                 SOS, emergency contacts, SMS config.
  app/services/
    video_detector.py         Lazy-loading wrapper: YOLO pipeline if
                              available, else OpenCV motion/edge fallback.
    audio_detector.py         Lazy-loading wrapper: YAMNet if available,
                              else DSP (RMS/ZCR/FFT) fallback.
    fusion_engine.py          MultimodalFusionEngine (see below).
    rtsp_camera.py            RTSP/HTTP/USB camera reader + per-frame
                              detection loop.
    alert_service.py          Alert persistence + WebSocket broadcast
                              to connected stream clients.
    sms_alert_service.py      Twilio -> Fast2SMS -> simulated SMS chain,
                              30s per-number rate limit.
  app/ml/
    yolo_violence_detector.py YOLOv8n + YOLOv8n-pose inference and the
                              heuristic violence score (person count,
                              weapon classes, pose aggression, proximity,
                              motion). OpenCV fallback if ultralytics is
                              missing.
    yamnet_audio_detector.py  YAMNet (TensorFlow Hub) inference, mapping
                              of AudioSet classes to distress categories
                              (scream, gunshot, explosion, glass_breaking,
                              siren). DSP fallback if TensorFlow is
                              missing.
  app/models/                 Pydantic schemas (user, alert).
  tests/test_fusion_engine.py 22 pytest cases for the fusion engine.
notebooks/                    Reference training script + dataset notes.
                              Not used by the running system.
check_env.py                  Reports which detectors the current
                              Python environment will actually get.
start_safesense.bat           Windows launcher (venv + deps + server).
docker-compose.yml            Backend + MongoDB containers (API only;
                              see limitations).
```

Both ML wrappers also contain optional hooks for custom-trained weights
(`backend/models/violence_classifier.h5`,
`backend/models/yamnet_distress_head.h5`). That directory is not in this
repo and no such weights are used by the running system; if the files are
absent the code simply skips them.

## Data flow

### Live browser stream (`/ws/stream`)

```text
Browser (monitor page)
  webcam frame (JPEG, base64 in JSON) + mic chunk (PCM16 16 kHz, base64)
        |  WebSocket, optional ?token=<JWT>
        v
routes/stream.py
  receiver task keeps only the NEWEST frame/chunk (latest-frame-only;
  older frames are dropped rather than queued, so results stay current
  even when CPU inference is slower than the ~15 fps input)
        |
        +--> video_detector.process_frame()   (in a worker thread)
        +--> audio_detector.process_audio_buffer()  (concurrently)
        |
  modality caches: last video result valid 2 s, last audio result 3 s,
  so an audio-only message still fuses against recent video (and the
  gauge does not flicker to 0 between frames)
        v
  fusion_engine.process(video_result, audio_result)
        v
  DETECTION_RESULT JSON back over the same WebSocket
  (scores, severity, is_alert, bboxes, persons, weapons, latencies)
        |
        +--> if is_alert and >5 s since last alert this session:
             alert_service.create_alert() -> MongoDB or memory,
             broadcast NEW_ALERT to connected stream sockets,
             and (HIGH/CRITICAL, if SMS configured) an SMS in a thread
```

Fusion weights can be sent with stream messages (the settings page saves
them to `localStorage`; `frontend/js/stream.js` forwards them), which
calls `set_weights()` on the shared engine instance.

### Phone-as-camera / CCTV (`/ws/cctv` + `services/rtsp_camera.py`)

The browser sends `{"action": "start", "url": ..., "stream_id": ...}`.
The URL may be an RTSP stream, an HTTP stream (typical phone IP-camera
apps), or a local camera index. The backend opens it with OpenCV
(`cv2.VideoCapture`, buffer size 1), processes at most 10 fps, resizes
frames to 640 px wide, and runs each frame through the video detector.
There is no audio on this path: the audio score is fixed at 0.0, so the
fused score is `0.6 x video` unless the >0.85 confidence boost fires —
in practice a CCTV-only alert needs a very confident video score.
Results (`CAMERA_DETECTION`, with a thumbnail every 5th frame) go back
over the WebSocket; alerts are rate-limited to one per 5 s, with the
same optional SMS step as the browser stream. One reconnect attempt is
made if the camera drops.

### Uploaded file (`POST /api/upload/analyze`, JWT required)

```text
Upload (max 200 MB)
  video: up to 30 evenly spaced frames sampled with cv2.VideoCapture,
         each JPEG-encoded and run through the video detector;
         video score = max frame score, plus a per-frame timeline
  audio track / audio file: ffmpeg demuxes/converts to 16 kHz mono
         PCM16 (if ffmpeg is missing, audio is skipped with a note
         in the response instead of failing the request)
        v
  a FRESH MultimodalFusionEngine per upload (so offline analysis does
  not pollute the live stream's smoothing buffers)
        v
  JSON result; an alert record is created if is_alert
```

### SOS / safety (`/api/safety/*`, JWT required)

Emergency contacts and the SMS phone/enabled flag are stored in a JSON
file (`backend/app/data/safety_store.json`, created at runtime) so they
survive restarts. `POST /api/safety/sos` sends an SMS with the supplied
location to all contacts through the provider chain below and reports
honestly whether it was sent, simulated, or failed.

## Fusion engine (`app/services/fusion_engine.py`)

Inputs are a video result and an audio result, each with a `score` in
0–1 and `detected_classes`. The maths:

```text
smooth_video = EMA of video scores over a rolling 1.5 s time window
               (exponential weights, recent frames weighted more;
               a time window, not a frame count, so behaviour does
               not change with frame rate)
audio        = raw audio score, NOT smoothed (a scream is short)

combined     = 0.6 * smooth_video + 0.4 * audio

confidence boost:
  if smooth_video > 0.85 or audio > 0.85:
      combined = max(combined, 0.90 * max(smooth_video, audio))

combined is clipped to [0, 1] and rounded to 3 decimals.

severity:  combined < 0.45          NORMAL
           0.45 <= combined < 0.70  WARNING
           0.70 <= combined < 0.80  HIGH      <- alert fires here
           combined >= 0.80         CRITICAL  <- alert fires here
is_alert = combined >= alert_threshold (default 0.70, not 0.80)
```

Weights and the alert threshold are runtime-adjustable via
`set_weights(video, audio, threshold)`. One engine instance is shared
by the live browser stream and the CCTV path (so their smoothing
history and any weight change are shared too — a known simplification,
see limitations); uploads use a fresh instance each time. The 5-second
alert rate limit lives in the stream/camera code, not in the engine.

## Detectors and graceful degradation

| Layer | Primary | Fallback | How you can tell |
| --- | --- | --- | --- |
| Video | YOLOv8n + YOLOv8n-pose (ultralytics, weights auto-download on first use) | OpenCV frame-difference motion + edge-density heuristic | `GET /health` -> `models.video_detector`: `pending (loads on first request)`, `yolov8`, or `opencv-fallback` |
| Audio | YAMNet via TensorFlow Hub (optional `requirements-ml.txt`) | DSP heuristic: RMS volume, zero-crossing rate, FFT scream-band (1–4 kHz) energy, crest factor | `GET /health` -> `models.audio_detector`: `pending ...`, `yamnet`, or `dsp-fallback` |
| Database | MongoDB via Motor (`MONGODB_URL`, db `safesense_db`) | In-memory lists (data lost on restart) | `GET /health` -> `database` |
| SMS | Twilio, then Fast2SMS | Simulated: logged and reported as simulated, never as sent | `GET /api/safety/sms-config` -> `provider`, `simulated` |

Models load lazily on the first request that needs them, so server
startup never blocks on downloads. `python check_env.py` (run with the
same Python that runs the app) prints up front which detectors that
environment will get.

The video heuristic combines: weapon-class presence (strongest signal,
score floor 0.80), and for 2+ people a mix of motion (0.30), person
proximity (0.35), and pose aggression (0.35), scaled by person count.
The audio mapping weights selected AudioSet classes by a per-class
severity factor and takes the maximum distress category score.

## Auth

- Signup/login (`/api/auth/*`) hash passwords with bcrypt (passlib) and
  return a JWT (HS256, python-jose, 7-day expiry) signed with
  `SECRET_KEY`. If `SECRET_KEY` is unset, an ephemeral random key is
  generated at startup and a warning is logged — tokens then break on
  every restart.
- REST routes (alerts, analytics, upload, safety) require
  `Authorization: Bearer <token>` via the `get_current_user` dependency,
  which re-checks the user still exists in the store.
- The browser stream WebSocket accepts an optional token query parameter:
  a present but invalid token is rejected (close code 4401), an absent
  token is allowed for local demo use. The CCTV WebSocket **requires** a
  valid token query parameter (it makes the server open a client-supplied
  camera URL), and `GET /api/cameras` requires the Bearer header like the
  other REST routes. Signup always creates a plain `user` — a
  client-supplied `role` is ignored; admin comes only from the demo seed
  or direct DB access.
- Demo seed: with `ALLOW_DEMO_SEED` unset/true (the code default), a
  demo admin and sample alerts are seeded into the **in-memory** store
  at import time. If MongoDB is connected, that seed is not in MongoDB,
  so the demo login will not work against a fresh MongoDB — create an
  account via signup instead. Set `ALLOW_DEMO_SEED=false` and a real
  `SECRET_KEY` for anything beyond local evaluation.

## Storage

- MongoDB collections: `users`, `alerts` (alert documents carry scores,
  severity, detected classes, source, timestamp, resolved flag, notes,
  and an optional base64 JPEG thumbnail). Without MongoDB the same
  shapes live in in-memory lists.
- Safety contacts / SMS config: JSON file on disk (see above), global
  to the server rather than per-user.
- No uploaded files are kept: uploads go to a temp file that is deleted
  after analysis.

## Configuration

Environment variables only; see `.env.example` for the full list with
placeholders. Note that the code reads the process environment directly
(`os.getenv` / `os.environ`) — it does not load a `.env` file by itself,
so variables must be exported in the shell (or passed via Docker)
before the backend starts.

## Known limitations (by design or not yet fixed)

- No custom-trained classifier and no benchmarked accuracy, precision,
  recall, or latency. Heuristic scores will false-alarm on some normal
  activity and miss some real incidents.
- CCTV/phone-camera path is video-only (audio score 0), which raises
  the effective bar for an alert there (see data flow above).
- One shared fusion engine and shared detector state across all live
  clients and cameras; not designed for many simultaneous streams.
- Safety contacts/SMS config are single global values, not per-user.
- Phone-as-camera across different networks (not the same LAN) depends
  on the phone app and NAT behaviour and is the least reliable setup.
- The Docker image contains only the backend, so the web UI under
  `/app` is not served from the compose setup — use the local run for
  the UI, or treat compose as API + MongoDB only.
- `backend/run.py` is a development server (`reload=True`, plain HTTP).
  A real deployment would need HTTPS, a production process setup, demo
  seed disabled, and a real `SECRET_KEY`.
