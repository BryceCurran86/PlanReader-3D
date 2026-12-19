<#
.SYNOPSIS
    PlanReader 3D — Single Local Release Launch & Verification Procedure (AG-R25)
.DESCRIPTION
    Starts PlanReader 3D VR Studio + Commercial API (Desktop HTTP :8765 & Quest 3 HTTPS :8443),
    optionally starts the Streamlit estimator workspace (:8501), prints exact commit SHA,
    VR bundle version, and LAN Quest 3 URL, and runs scripts/verify_production_deploy.py.
#>
param(
    [switch]$WithStreamlit,
    [switch]$SkipSmokeTest
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$Python = "C:\Users\bryce\.gemini\antigravity\scratch\.venv_planreader\Scripts\python.exe"
if (-not (Test-Path $Python)) { $Python = "python" }

Push-Location $RepoRoot
try {
    $CommitSha = (git rev-parse --short HEAD).Trim()
    $Branch = (git rev-parse --abbrev-ref HEAD).Trim()
    $DistBundle = (Get-ChildItem "$RepoRoot\vr-editor\dist\assets\index-*.js" -ErrorAction SilentlyContinue | Select-Object -First 1).Name

    Write-Host "============================================================" -ForegroundColor Cyan
    Write-Host " PlanReader 3D Local Release Candidate" -ForegroundColor Cyan
    Write-Host " Branch: $Branch | Commit: $CommitSha | VR Bundle: $DistBundle" -ForegroundColor Cyan
    Write-Host "============================================================" -ForegroundColor Cyan

    # Launch VR Studio + Commercial API (HTTP 8765 + Quest 3 HTTPS 8443)
    Start-Process -FilePath $Python -ArgumentList "pb_vr_local_suite_server.py" -WorkingDirectory $RepoRoot -WindowStyle Minimized
    Start-Sleep -Seconds 2

    if ($WithStreamlit) {
        Start-Process -FilePath $Python -ArgumentList "-m", "streamlit", "run", "pb_planreader_v133_app.py", "--server.port", "8501", "--server.headless", "true" -WorkingDirectory $RepoRoot -WindowStyle Minimized
        Write-Host "Streamlit Estimator UI: http://127.0.0.1:8501/" -ForegroundColor Green
    }

    Write-Host "Desktop VR Studio:      http://127.0.0.1:8765/" -ForegroundColor Green
    Write-Host "Builder Dashboard:      http://127.0.0.1:8765/dashboard" -ForegroundColor Green
    Write-Host "Onboarding Wizard:      http://127.0.0.1:8765/onboarding" -ForegroundColor Green
    Write-Host "Pricing & ROI:          http://127.0.0.1:8765/pricing" -ForegroundColor Green

    if (-not $SkipSmokeTest) {
        Write-Host "`nRunning live local smoke verification..." -ForegroundColor Yellow
        & $Python "$RepoRoot\scripts\verify_production_deploy.py" "http://127.0.0.1:8765"
    }
} finally {
    Pop-Location
}
