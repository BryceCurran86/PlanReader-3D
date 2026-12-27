@echo off
setlocal EnableExtensions
title PlanReader 3D, VR Studio & JobHub — Full Commercial Suite Launcher

echo ============================================================================
echo   PlanReader 3D + VR Studio + JobHub — Local Commercial Suite Launcher
echo ============================================================================
echo.

set "PR_DIR=C:\Users\bryce\Documents\PB-PlanReader-3D"
set "PR_PY=C:\Users\bryce\.gemini\antigravity\scratch\.venv_planreader\Scripts\python.exe"
set "JH_DIR=C:\Users\bryce\Documents\Jobhub"
set "JH_PY=C:\Users\bryce\Documents\Jobhub\.venv\Scripts\python.exe"

if not exist "%PR_PY%" (
  echo [ERROR] PlanReader Python venv not found at %PR_PY%
  pause
  exit /b 1
)
if not exist "%JH_PY%" (
  echo [ERROR] JobHub Python venv not found at %JH_PY%
  pause
  exit /b 1
)

echo [1/3] Checking VR Studio ^& Commercial Builder Dashboard (HTTP 8765 / Quest 3 HTTPS 8443)...
powershell -NoProfile -Command "try { if((Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 'http://127.0.0.1:8765/api/health').StatusCode -eq 200){ exit 0 } } catch {}; exit 1"
if errorlevel 1 (
  start "PlanReader VR Studio (8765/8443)" /D "%PR_DIR%" cmd /k ""%PR_PY%" pb_vr_local_suite_server.py"
) else (
  echo   Already running on port 8765.
)

echo [2/3] Checking PlanReader 3D Take-Off App (http://127.0.0.1:8501)...
powershell -NoProfile -Command "try { if((Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 'http://127.0.0.1:8501/_stcore/health').StatusCode -eq 200){ exit 0 } } catch {}; exit 1"
if errorlevel 1 (
  start "PlanReader 3D Take-Off (8501)" /D "%PR_DIR%" cmd /k ""%PR_PY%" -m streamlit run pb_planreader_3d_app.py --server.address 127.0.0.1 --server.port 8501 --server.headless true"
) else (
  echo   Already running on port 8501.
)

echo [3/3] Checking JobHub Pilot Operations App (http://127.0.0.1:8502)...
powershell -NoProfile -Command "try { if((Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 'http://127.0.0.1:8502/_stcore/health').StatusCode -eq 200){ exit 0 } } catch {}; exit 1"
if errorlevel 1 (
  start "JobHub Operations (8502)" /D "%JH_DIR%" cmd /k ""%JH_PY%" -m streamlit run app.py --server.address 127.0.0.1 --server.port 8502 --server.headless true"
) else (
  echo   Already running on port 8502.
)

echo.
echo Waiting for services to come online...
powershell -NoProfile -Command "$urls=@('http://127.0.0.1:8765/api/health','http://127.0.0.1:8501/_stcore/health','http://127.0.0.1:8502/_stcore/health'); for($i=0;$i -lt 30;$i++){ $ok=0; foreach($u in $urls){ try { if((Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 $u).StatusCode -eq 200){ $ok++ } } catch {} }; if($ok -eq $urls.Count){ Write-Host 'All 3 apps online!' -ForegroundColor Green; break }; Start-Sleep -Seconds 1 }"

echo.
echo ============================================================================
echo   Builder Pipeline Dashboard : http://127.0.0.1:8765/dashboard
echo   3D ^& VR Studio (Desktop)   : http://127.0.0.1:8765/
echo   PlanReader 3D Take-Off     : http://127.0.0.1:8501/
echo   JobHub Pilot Operations    : http://127.0.0.1:8502/
echo ============================================================================
start "" "http://127.0.0.1:8765/dashboard"
endlocal
