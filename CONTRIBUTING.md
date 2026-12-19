# Contributing to SafeSense

SafeSense is a final-year student project (four-person team, LTCE Mumbai),
so this is kept short and practical. Issues and pull requests are welcome,
especially bug reports with the exact steps and logs that reproduce them.

## Setup

You need Python 3.10+ and, for analysing uploaded files, `ffmpeg` on PATH.
MongoDB is optional — without it the backend uses an in-memory store and
data does not persist across restarts.

```bash
git clone <this-repo-url>
cd safesense

python -m venv venv
# Windows:  venv\Scripts\activate
# Linux/macOS:
source venv/bin/activate

pip install -r backend/requirements.txt
# Optional, heavy: YAMNet audio model. Without it, audio detection uses
# the built-in DSP fallback and everything else works the same.
# pip install -r backend/requirements-ml.txt

python check_env.py   # shows which detectors your environment will get
cd backend
python run.py         # http://localhost:8000/app/index.html
```

On Windows, `start_safesense.bat` from the repo root does the venv,
install, and start steps for you.

Configuration is via environment variables — see `.env.example` for the
full list. Note the backend reads the process environment directly and
does not load a `.env` file by itself, so export the variables in your
shell before starting it. Never commit real keys or tokens; if you paste
one somewhere by accident, regenerate it.

## Run the tests

The fusion engine tests need no camera, microphone, models, or running
server:

```bash
pip install pytest
cd backend
PYTHONPATH=. python -m pytest tests/test_fusion_engine.py -v
```

Windows PowerShell:

```powershell
cd backend
$env:PYTHONPATH = "."
python -m pytest tests\test_fusion_engine.py -v
```

Please make sure these pass before opening a PR. If you change fusion
behaviour (weights, smoothing, boost, thresholds), update or add tests
that pin the new behaviour — the alert threshold firing at 0.70 (HIGH),
not 0.80 (CRITICAL), is covered by a regression test on purpose.

## Pull requests

- Keep changes small and focused; one fix or feature per PR.
- Say what you changed, why, and how you tested it (commands run, what
  you clicked through). If you could not test something, say so.
- Match the existing style: plain Python, comments that explain *why*,
  no new framework or build step for the frontend (vanilla JS).
- Do not add model weights, datasets, uploads, or recordings to git —
  `.gitignore` already covers the usual cases.
- Be honest in docs and UI text: no accuracy/latency numbers we have not
  measured, and never report an SMS as sent when it was only simulated.
  If a detector falls back (no YOLO, no YAMNet, no MongoDB), the health
  endpoint and logs should keep saying so.

## Reporting bugs

Include: your OS and Python version, the output of `python check_env.py`,
the backend log lines around the failure, and the steps to reproduce.
For detection-quality reports, describe the clip/scene (or attach a
short sample if you are comfortable sharing it) and what score/severity
you saw versus what you expected.
