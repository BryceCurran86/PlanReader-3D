@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo   PlanReader 3D - Complete Residential Takeoff & VR Suite
echo ============================================================
echo.

set "PY_EXE=python"
if exist "C:\Users\bryce\.gemini\antigravity\scratch\.venv_planreader\Scripts\python.exe" (
    set "PY_EXE=C:\Users\bryce\.gemini\antigravity\scratch\.venv_planreader\Scripts\python.exe"
)

echo [1/2] Starting PlanReader 3D Local VR Suite Server (Desktop 8765 / Quest 3 HTTPS 8443)...
start "PlanReader 3D VR Server" /min "%PY_EXE%" pb_vr_local_suite_server.py

echo [2/2] Starting PlanReader 3D Take-off & Estimating App (http://127.0.0.1:8501)...
start "" http://127.0.0.1:8501
"%PY_EXE%" -m streamlit run pb_planreader_v133_app.py --server.port 8501 --server.address 127.0.0.1 --browser.gatherUsageStats false
endlocal
