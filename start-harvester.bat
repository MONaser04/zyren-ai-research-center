@echo off
setlocal EnableExtensions
title ZYREN AI Research Center + Harvester v1.3 - Mission Control
set "UV_LINK_MODE=copy"

set "ROOT_DIR=%~dp0"
if "%ROOT_DIR:~-1%"=="\" set "ROOT_DIR=%ROOT_DIR:~0,-1%"
set "PORT=8787"
set "URL=http://127.0.0.1:%PORT%"

echo.
echo ================================================================
echo   ZYREN AI RESEARCH CENTER + HARVESTER v1.3 - Mission Control
echo ================================================================
echo   Workspace : %ROOT_DIR%
echo   Dashboard : %URL%
echo.

:: Check if Mission Control is already listening on port 8787
netstat -ano | findstr /R /C:":%PORT% .*LISTENING" >nul 2>&1
if %ERRORLEVEL%==0 (
    echo [INFO] Mission Control is already running on %URL%.
    echo [INFO] Opening dashboard in your default browser...
    start "" "%URL%"
    exit /b 0
)

if not exist "%ROOT_DIR%\harvester\pyproject.toml" (
    echo [ERROR] Could not find harvester package at: %ROOT_DIR%\harvester
    pause
    exit /b 1
)

echo [INFO] Starting ZYREN Harvester Mission Control on %URL% ...
echo [INFO] Keep this window open while using the dashboard (Ctrl+C to stop).
echo.

cd /d "%ROOT_DIR%"
if exist "%ROOT_DIR%\.venv\Scripts\python.exe" (
    "%ROOT_DIR%\.venv\Scripts\python.exe" -m zrc_harvester.cli --root "%ROOT_DIR%" ui --port %PORT% --zrc-root "%ROOT_DIR%"
) else (
    where uv >nul 2>&1
    if errorlevel 1 (
        echo [ERROR] Neither .venv nor 'uv' was found. Install uv from https://docs.astral.sh/uv/ and run: uv sync --all-packages
        pause
        exit /b 1
    )
    uv run --package zrc-harvester zrc-harvest --root "%ROOT_DIR%" ui --port %PORT% --zrc-root "%ROOT_DIR%"
)

if errorlevel 1 (
    echo.
    echo [ERROR] ZYREN Harvester exited with code %ERRORLEVEL%.
    pause
    exit /b %ERRORLEVEL%
)
endlocal
