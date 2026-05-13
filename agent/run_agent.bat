@echo off
REM ══════════════════════════════════════════════════════════════
REM TaskMaster Agent — Run Script
REM Activates the virtual environment and starts the agent loop
REM with the system tray icon and all integrated modules.
REM
REM For running as a standalone process (not a Windows service).
REM To install as a service instead, use: install_service.bat
REM
REM Usage:
REM   run_agent.bat              Start agent normally
REM   run_agent.bat --service    Install and start as Windows service
REM ══════════════════════════════════════════════════════════════

echo.
echo ╔══════════════════════════════════════════════════════════╗
echo ║     TaskMaster Agent                                    ║
echo ╚══════════════════════════════════════════════════════════╝
echo.

REM ── Check venv exists ──────────────────────────────────────
if not exist venv\Scripts\activate.bat (
    echo [!] Virtual environment not found.
    echo     Running setup_installer.bat to create it...
    echo.
    call setup_installer.bat
    if %errorlevel% neq 0 (
        echo ERROR: Setup failed. Cannot start agent.
        pause
        exit /b 1
    )
)

REM ── Service mode — install and start as a Windows service ──
if "%1"=="--service" (
    echo [SERVICE] Installing and starting as Windows service...
    call install_service.bat
    exit /b %errorlevel%
)

REM ── Normal mode — run agent directly with tray icon ────────
echo [START] Activating virtual environment...
call venv\Scripts\activate.bat

echo [START] Starting TaskMaster Agent...
echo.
echo  Server:    Check .env for TASKMASTER_URL
echo  Agent ID:  Check .env for AGENT_ID
echo  Tray:      System tray icon will appear
echo  Logs:      logs\agent.log (rotates daily)
echo.
echo  Press Ctrl+C or use tray icon to stop.
echo.

python agent.py

echo.
echo  Agent stopped.
pause
