@echo off
setlocal EnableExtensions
title ZYREN Harvester v1.2 - Mission Control
set "UV_LINK_MODE=copy"

set "ROOT_DIR=%~dp0"
if "%ROOT_DIR:~-1%"=="\" set "ROOT_DIR=%ROOT_DIR:~0,-1%"
set "HARVESTER_DIR=%ROOT_DIR%\harvester"
set "PORT=8787"
set "URL=http://127.0.0.1:%PORT%"

:: Auto-detect sibling Zyren Research Center repo if present
set "ZRC_ARG="
for %%I in ("%ROOT_DIR%\..\zyren-research-center") do set "CANDIDATE_ZRC=%%~fI"
if exist "%CANDIDATE_ZRC%\AGENTS.md" (
    set "ZRC_ARG=--zrc-root "%CANDIDATE_ZRC%""
)

echo.
echo ================================================================
echo   ZYREN HARVESTER v1.2 - Mission Control Launcher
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

:: Verify uv is installed
where uv >nul 2>&1
if errorlevel 1 (
    echo [ERROR] 'uv' was not found on PATH.
    echo         Install uv from https://docs.astral.sh/uv/ and try again.
    pause
    exit /b 1
)

if not exist "%HARVESTER_DIR%\pyproject.toml" (
    echo [ERROR] Could not find harvester package at: %HARVESTER_DIR%
    pause
    exit /b 1
)

echo [INFO] Starting ZYREN Harvester Mission Control on %URL% ...
echo [INFO] Keep this window open while using the dashboard (Ctrl+C to stop).
echo.

cd /d "%HARVESTER_DIR%"
if exist ".venv\Scripts\python.exe" (
    .venv\Scripts\python.exe -m zrc_harvester.cli ui --port %PORT% %ZRC_ARG%
) else (
    uv run zrc-harvest ui --port %PORT% %ZRC_ARG%
)

if errorlevel 1 (
    echo.
    echo [ERROR] ZYREN Harvester exited with code %ERRORLEVEL%.
    pause
    exit /b %ERRORLEVEL%
)
endlocal
