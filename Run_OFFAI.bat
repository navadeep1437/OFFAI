@echo off
setlocal EnableExtensions EnableDelayedExpansion

REM Resolve directory safely even when path contains spaces
set "ROOT_DIR=%~dp0"
if "%ROOT_DIR:~-1%"=="\" set "ROOT_DIR=%ROOT_DIR:~0,-1%"
set "BACKEND_DIR=%ROOT_DIR%\BACKEND"
set "LOG_DIR=%TEMP%\OFFAI_logs"
if exist "H:\My Drive\" set "LOG_DIR=H:\My Drive\OFFAI\logs"
set "LAUNCHER_LOG=%LOG_DIR%\launcher.log"
set "SERVER_PY=%BACKEND_DIR%\server.py"
set "LLAMA_EXE=%BACKEND_DIR%\runtime\llama-server.exe"

if not exist "%LOG_DIR%" mkdir "%LOG_DIR%" >nul 2>&1

echo [%date% %time%] Starting OFFAI from "%ROOT_DIR%" > "%LAUNCHER_LOG%"

if not exist "%SERVER_PY%" (
    echo [ERROR] Missing backend entrypoint: "%SERVER_PY%"
    echo [%date% %time%] ERROR: Missing "%SERVER_PY%" >> "%LAUNCHER_LOG%"
    pause
    exit /b 1
)

if not exist "%LLAMA_EXE%" (
    echo [ERROR] Missing local inference runtime: "%LLAMA_EXE%"
    echo [%date% %time%] ERROR: Missing "%LLAMA_EXE%" >> "%LAUNCHER_LOG%"
    pause
    exit /b 1
)

REM Locate Python 3 without hitting Windows Store stub
set "PYTHON_CMD="
py -3 --version >nul 2>&1
if %ERRORLEVEL%==0 (
    set "PYTHON_CMD=py -3"
) else (
    for /f "delims=" %%P in ('where python 2^>nul') do (
        echo "%%P" | findstr /I "WindowsApps" >nul
        if errorlevel 1 (
            if not defined PYTHON_CMD set "PYTHON_CMD=%%P"
        )
    )
)

if not defined PYTHON_CMD (
    echo [ERROR] Python 3 was not found on PATH.
    echo Please install Python 3.10+ from python.org or ensure 'py -3' works.
    echo [%date% %time%] ERROR: Python 3 not found >> "%LAUNCHER_LOG%"
    pause
    exit /b 1
)

echo ==================================================
echo   OFFAI - 100%% Offline Local AI
echo   Root: "%ROOT_DIR%"
echo   Logs: "%LOG_DIR%"
echo ==================================================
echo Starting local server... Press Ctrl+C to stop.
echo.

echo [%date% %time%] Launching with %PYTHON_CMD% >> "%LAUNCHER_LOG%"
if "%PYTHON_CMD%"=="py -3" (
    py -3 "%SERVER_PY%" %*
) else (
    "%PYTHON_CMD%" "%SERVER_PY%" %*
)

set "EXIT_CODE=%ERRORLEVEL%"
echo [%date% %time%] Server exited with code %EXIT_CODE% >> "%LAUNCHER_LOG%"
if not "%EXIT_CODE%"=="0" (
    echo.
    echo [ERROR] OFFAI exited with code %EXIT_CODE%.
    echo Check logs at: "%LOG_DIR%\offai.log" and "%LOG_DIR%\llama_server.log"
    pause
)
exit /b %EXIT_CODE%
