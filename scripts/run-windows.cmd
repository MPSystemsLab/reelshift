@echo off
rem Starts the Reelshift API (port 8804) and MLflow UI (port 5084) on this computer only.
cd /d "%~dp0\.."
set OPENBLAS_NUM_THREADS=1
set MLFLOW_ENABLE_TELEMETRY=false
set MLFLOW_DISABLE_AGENT_HINT=1
set MLFLOW_ENABLE_ASYNC_LOGGING=false
where uv.exe >nul 2>nul
if errorlevel 1 (
  echo Install uv from https://docs.astral.sh/uv/ or follow the pip steps in README.md.
  pause
  exit /b 1
)
echo Keep this window open. Visit http://127.0.0.1:8804/demo/stream.html after startup.
uv.exe run --no-project --python 3.11 --with-requirements requirements.txt python service\stream_host.py
pause
