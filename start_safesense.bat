@echo off
REM ============================================================
REM  SafeSense - one-click start (Windows)
REM  Double-click this file. It:
REM    1. frees port 8000 from any old SafeSense still running
REM    2. creates a private Python environment (venv) if needed
REM    3. installs the project packages INTO that venv (first run)
REM    4. starts the server with the venv's Python
REM  Using the venv matters: a bare "python"/"py" command may pick a
REM  Python that does not have the project packages installed, which
REM  silently drops the app into weak fallback detection (no YOLO,
REM  no bounding boxes).
REM ============================================================
cd /d %~dp0
echo ============================================
echo  SafeSense - starting
echo ============================================

REM 1. Free port 8000 from stale servers
for /f "tokens=5" %%a in ('netstat -ano ^| findstr :8000 ^| findstr LISTENING') do taskkill /PID %%a /F >nul 2>&1

REM 2. Create the venv on first run
if not exist venv\Scripts\python.exe (
  echo [setup] Creating virtual environment...
  py -m venv venv
  if not exist venv\Scripts\python.exe (
    echo [ERROR] venv ban nahi paya. Python python.org se install karke
    echo         "Add python.exe to PATH" wala option tick karo, phir dobara try karo.
    pause
    exit /b 1
  )
)
call venv\Scripts\activate.bat

REM 3. Install packages on first run (marker file remembers it is done)
if not exist venv\.deps_done (
  echo [setup] Packages install ho rahe hain - pehli baar 10-20 minute lag sakte hain, window band mat karna...
  python -m pip install --upgrade pip
  pip install -r backend\requirements.txt
  if errorlevel 1 (
    echo [ERROR] Package install fail hua. Internet check karke dobara chalao.
    pause
    exit /b 1
  )
  echo [setup] Optional YAMNet TensorFlow try kar rahe hain - fail ho to bhi project chalega DSP fallback ke saath...
  pip install -r backend\requirements-ml.txt
  echo done > venv\.deps_done
)

REM 4. Quick environment report (which detectors will be live)
python check_env.py

echo.
echo  Server start ho raha hai.
echo  Browser me kholo:  http://localhost:8000/app/index.html
echo  Login: admin@safesense.ai / admin123
echo  Band karne ke liye is window me Ctrl+C dabao.
echo.
python backend\run.py
pause
