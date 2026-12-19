# SafeSense — Audio + Video Violence & Distress Detection

SafeSense is a final-year major project that watches a camera feed and listens
to its audio at the same time, scores each stream for signs of violence or
distress, fuses the two scores into one threat level, and raises alerts
(including SOS SMS alerts to emergency contacts) when that level crosses a
threshold.

It is built by a four-person student team at LTCE: **Mayank, Shivam Pandey,
Nitin Pal, and Piyush Singh**.

> **Honest scope:** SafeSense does **not** contain a custom-trained violence
> classifier, and we do **not** claim a measured accuracy or latency figure.
> The vision and audio models are pretrained (YOLOv8 on COCO, YAMNet on
> AudioSet); our own contribution is the heuristic scoring on top of them and
> the multimodal fusion engine that combines the two. Evaluation so far is
> qualitative, on recorded clips. See [Limitations](#limitations--future-work).

**Status:** working student prototype for local/demo use — live stream,
upload analysis, alerts, and SOS flows run end to end, with graceful
fallbacks when optional pieces (MongoDB, YAMNet/TensorFlow, SMS provider)
are not configured. Not a production or certified safety system.
Architecture details: [ARCHITECTURE.md](ARCHITECTURE.md); contributing:
[CONTRIBUTING.md](CONTRIBUTING.md); configuration template:
[.env.example](.env.example).

## Key features

- **Live monitoring** over WebSocket — browser webcam/mic stream, plus
  phone-as-IP-camera and CCTV sources over RTSP/HTTP.
- **Offline analysis** — upload a video or audio file and get a fused
  violence/distress score for it.
- **Multimodal fusion** — video and audio scores combined by a custom
  weighted fusion engine with temporal smoothing and a confidence boost
  (details below).
- **Alerts dashboard** — alert history, severity levels, and analytics
  summary.
- **SOS / safety module** — emergency contacts and SOS alerting with a
  multi-provider SMS fallback chain: Twilio → Fast2SMS → simulated
  (logged only, never falsely reported as sent).
- **JWT authentication** with signup/login, and a demo seed account for
  local evaluation (disable it for any real deployment).
- **Graceful degradation** — if MongoDB is unavailable the backend falls
  back to an in-memory store; if the optional TensorFlow/YAMNet stack is not
  installed, audio detection uses a built-in DSP fallback; if YOLOv8 is not
  available, video detection falls back to an OpenCV heuristic pipeline.
  The `/health` endpoint reports the real state of each detector.

## Architecture

```text
  Browser webcam/mic ──┐
  Phone IP camera ─────┤  WebSocket / RTSP / HTTP
  CCTV (RTSP) ─────────┤
  Uploaded file ───────┘
                       │
                       ▼
              ┌─────────────────┐
              │  FastAPI backend │
              └────────┬────────┘
          ┌────────────┴────────────┐
          ▼                         ▼
  Video detector              Audio detector
  YOLOv8 / YOLOv8-pose        YAMNet (AudioSet)
  (COCO pretrained)           or DSP fallback
  + custom heuristics         + distress-class mapping
          │                         │
          └────────────┬────────────┘
                       ▼
              Multimodal fusion engine
              (weighted late fusion)
                       │
          ┌────────────┼─────────────┐
          ▼            ▼             ▼
      MongoDB      Alerts /      SMS alerting
      (or memory   analytics     Twilio → Fast2SMS
       fallback)                 → simulated
                       │
                       ▼
              Vanilla JS frontend
              (dashboard, monitor, upload,
               alerts, safety, settings)
```

## Fusion engine

The fusion engine (`backend/app/services/fusion_engine.py`) is the part we
designed and wrote ourselves. It takes a video score and an audio score
(each 0–1) and produces one combined score, a severity level, and an alert
flag:

- **Weights:** `combined = 0.6 × video + 0.4 × audio` (video is weighted
  higher because it is the more reliable modality in our setup).
- **Video smoothing:** the video score is exponentially smoothed (EMA) over
  a rolling **1.5-second time window**, so a single noisy frame does not
  spike the gauge, and the behaviour is the same regardless of frame rate.
- **Audio is not smoothed:** a scream is a short event, so the raw audio
  score is used as-is.
- **Confidence boost:** if either the smoothed video score or the audio
  score is **above 0.85**, the combined score is raised to at least
  `0.90 × max(video, audio)` — so one modality that is very confident (for
  example a lone scream with a calm picture) can still raise an alert.
- **Severity boundaries:**

  | Combined score | Severity | Alert? |
  | --- | --- | --- |
  | `< 0.45` | NORMAL | No |
  | `0.45 – < 0.70` | WARNING | No |
  | `0.70 – < 0.80` | HIGH | **Yes** |
  | `≥ 0.80` | CRITICAL | **Yes** |

  The alert threshold is **0.70**, not 0.80 — 0.80 is only the CRITICAL
  boundary. Weights and the alert threshold can be adjusted at runtime from
  the settings page (`set_weights`).

## Tech stack

| Layer | Technology |
| --- | --- |
| Backend | Python, FastAPI, Uvicorn, WebSockets |
| Vision | YOLOv8 / YOLOv8-pose via Ultralytics (COCO pretrained), OpenCV |
| Audio | YAMNet via TensorFlow Hub (AudioSet pretrained, optional), DSP fallback |
| Fusion | Custom weighted late-fusion engine (NumPy) |
| Database | MongoDB (Motor/PyMongo), in-memory fallback |
| Auth | JWT (python-jose), bcrypt password hashing (passlib) |
| SMS | Twilio, Fast2SMS, simulated fallback |
| Frontend | Vanilla HTML/CSS/JavaScript (no framework, no build step) |
| Deployment | Docker / docker-compose (optional) |

## Project structure

```text
safesense/
├── backend/
│   ├── app/
│   │   ├── main.py            # FastAPI app, router wiring, / and /health
│   │   ├── config.py          # Settings from environment variables
│   │   ├── database.py        # MongoDB + in-memory fallback, demo seed
│   │   ├── ml/                # YOLOv8 and YAMNet detector wrappers
│   │   ├── models/            # Alert and user schemas
│   │   ├── routes/            # auth, alerts, analytics, upload, stream, safety
│   │   └── services/          # fusion engine, detectors, RTSP, SMS, alerts
│   ├── tests/
│   │   └── test_fusion_engine.py   # 22 unit tests for the fusion engine
│   ├── requirements.txt       # Core dependencies
│   ├── requirements-ml.txt    # Optional YAMNet/TensorFlow stack
│   ├── Dockerfile
│   └── run.py                 # Entry point (uvicorn on port 8000)
├── frontend/                  # Vanilla JS pages: dashboard, monitor, upload,
│                              # alerts, safety, settings, login
├── notebooks/                 # Dataset notes and training scripts (reference)
├── check_env.py               # Environment/detector sanity check
├── start_safesense.bat        # Windows one-click launcher
├── docker-compose.yml
├── .env.example               # Configuration template (placeholders only)
├── .gitignore
├── ARCHITECTURE.md            # Components, data flow, fusion maths, limits
├── CONTRIBUTING.md
├── LICENSE
└── README.md
```

## Setup and run

### Prerequisites

- Python 3.10+ (the optional TensorFlow stack in `requirements-ml.txt`
  needs a Python version with TensorFlow wheels — see that file's notes)
- MongoDB running locally, **or** nothing: the backend falls back to an
  in-memory store if MongoDB is unreachable (data then does not persist
  across restarts)
- `ffmpeg` on PATH for analysing uploaded files

### Install and start

```bash
git clone <this-repo-url>
cd safesense

python -m venv venv
# Windows:  venv\Scripts\activate
# Linux/macOS:
source venv/bin/activate

pip install -r backend/requirements.txt

# Optional: YAMNet audio model (heavy; without it, audio uses the DSP fallback)
# pip install -r backend/requirements-ml.txt

cd backend
python run.py
```

Then open:

- Web app: <http://localhost:8000/app/index.html>
- API docs (Swagger): <http://localhost:8000/docs>
- Health check: <http://localhost:8000/health>

On Windows you can also just run `start_safesense.bat` from the repo root,
which creates the virtual environment, installs dependencies, and starts
the server.

With Docker instead:

```bash
docker compose up --build
```

### Configuration (environment variables)

All configuration is via environment variables. Never commit real values —
set them in your shell or deployment environment. See
[.env.example](.env.example) for a commented template; note the backend
reads the process environment directly and does not load a `.env` file by
itself, so export the variables before starting it.

| Variable | Default | Purpose |
| --- | --- | --- |
| `SECRET_KEY` | *(ephemeral, regenerated on restart)* | JWT signing key. **Set this in production** or login tokens break on every restart. |
| `MONGODB_URL` | `mongodb://localhost:27017` | MongoDB connection string. |
| `CORS_ORIGINS` | `http://localhost:8000,http://127.0.0.1:8000` | Comma-separated allowed CORS origins. |
| `ALLOW_DEMO_SEED` | `true` | Seeds a demo admin (`admin@safesense.ai` / `admin123`) and sample alerts for local evaluation. **Set to `false` for any real deployment** and create your own account. |
| `TWILIO_ACCOUNT_SID` | *(unset)* | Twilio account SID for real SMS alerts. |
| `TWILIO_AUTH_TOKEN` | *(unset)* | Twilio auth token. |
| `TWILIO_PHONE_NUMBER` | *(unset)* | Twilio sender number. |
| `FAST2SMS_API_KEY` | *(unset)* | Fast2SMS API key (used if Twilio is not configured). |
| `SMS_PROVIDER` | *(auto)* | Force a provider: `twilio`, `fast2sms`, or `simulated`. |

Example (placeholders only — replace with your own values, kept out of git):

```bash
export SECRET_KEY="your-own-long-random-secret"
export ALLOW_DEMO_SEED=false
export FAST2SMS_API_KEY="your-api-key"
```

If no SMS provider is configured, SOS alerts run in **simulated** mode:
they are logged and reported as simulated, never claimed as delivered.

## API overview

Interactive documentation is available at `/docs` when the server is
running. Main routes (all under `/api` unless noted):

| Method | Route | Purpose |
| --- | --- | --- |
| `GET` | `/` | Service status and links |
| `GET` | `/health` | Health plus honest per-detector state |
| `POST` | `/api/auth/signup` | Create an account, returns a JWT |
| `POST` | `/api/auth/login` | Log in, returns a JWT |
| `GET` | `/api/alerts` | List alerts |
| `POST` | `/api/alerts` | Create an alert |
| `PATCH` | `/api/alerts/{alert_id}` | Update an alert |
| `GET` | `/api/analytics/summary` | Analytics summary |
| `POST` | `/api/upload/analyze` | Analyse an uploaded video/audio file |
| `WS` | `/ws/stream` | Live webcam/mic streaming and scoring |
| `WS` | `/ws/cctv` | CCTV / IP-camera streaming and scoring |
| `GET` | `/api/cameras` | List configured cameras |
| `POST` | `/api/safety/sos` | Trigger an SOS alert |
| `GET` / `POST` | `/api/safety/contacts` | List / add emergency contacts |
| `GET` / `POST` | `/api/safety/sms-config` | View / update SMS configuration |
| `POST` | `/api/safety/send-alert` | Send a safety alert SMS |

All `/api` routes except signup/login and `/health` require a JWT
(`Authorization: Bearer <token>`); `/ws/cctv` requires the same JWT as a
`?token=` query parameter. Signup always creates a plain `user` account.

## Testing

The fusion engine has **22 unit tests** covering the severity/alert
boundaries (including a regression test that the alert threshold is 0.70,
not 0.80), the weighted-fusion maths, the >0.85 confidence boost, EMA
video smoothing vs. unsmoothed audio, runtime weight changes, and edge
cases. They need no camera, microphone, models, or running server.

```bash
pip install pytest
cd backend
PYTHONPATH=. python -m pytest tests/test_fusion_engine.py -v
```

On Windows PowerShell:

```powershell
cd backend
$env:PYTHONPATH = "."
python -m pytest tests\test_fusion_engine.py -v
```

## Limitations & future work

Being upfront about what this project is and is not:

- **No custom-trained classifier.** YOLOv8/YOLOv8-pose (COCO) and YAMNet
  (AudioSet) are pretrained models. The violence/distress scoring on top of
  them is our own heuristics (person/pose/proximity analysis, distress-class
  mapping, DSP energy features) plus the fusion engine. The training scripts
  under `notebooks/` are reference material for a future trained model; no
  trained weights are used by the running system.
- **No measured accuracy.** We have not benchmarked detection accuracy,
  precision/recall, or latency on a labelled dataset, so we do not quote
  such numbers. Evaluation so far is qualitative: recorded clips
  demonstrating that the pipeline detects and alerts end to end.
- **Heuristics have blind spots.** Pose/proximity heuristics and audio
  energy/class mapping will false-alarm on some normal activity and miss
  some real incidents. This is a student prototype, not a certified safety
  system — do not rely on it as your only line of protection.
- **Demo defaults are for local use only.** The seeded demo account and
  prefilled login form must be disabled/changed (`ALLOW_DEMO_SEED=false`,
  a real `SECRET_KEY`) before any deployment beyond your own machine.
- **Phone-as-camera across networks** (different Wi-Fi/mobile networks, not
  just the same LAN) is the least reliable part of the setup and depends on
  the phone's IP-camera app and network NAT behaviour.

Future work we would do next:

- Benchmark properly on a labelled dataset such as **RWF-2000** and report
  real precision/recall before making any accuracy claim.
- Train a dedicated violence classifier on that data and compare it against
  the current heuristic pipeline.
- Harden deployment: persistent accounts by default, HTTPS, and a
  production process setup instead of the development server.

## Team

Final-year major project, LTCE:

- Mayank
- Shivam Pandey
- Nitin Pal
- Piyush Singh

## License

MIT — see [LICENSE](LICENSE).
