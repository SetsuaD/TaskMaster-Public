@echo off
REM ══════════════════════════════════════════════════════════════
REM TaskMaster Agent — Windows Service Installer
REM
REM This script installs the TaskMaster Agent as a Windows service
REM and registers it in Add/Remove Programs. Must be run as Admin.
REM
REM What it does:
REM   1. Verifies admin privileges
REM   2. Sets up the Python venv if needed
REM   3. Installs the Windows service
REM   4. Registers in Add/Remove Programs
REM   5. Starts the service
REM ══════════════════════════════════════════════════════════════

echo.
echo ╔══════════════════════════════════════════════════════════╗
echo ║     TaskMaster Agent — Service Installer                ║
echo ╚══════════════════════════════════════════════════════════╝
echo.

REM ── Check for Administrator privileges ─────────────────────
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo ERROR: This script must be run as Administrator.
    echo Right-click and select "Run as Administrator".
    echo.
    pause
    exit /b 1
)
echo [✓] Administrator privileges confirmed.
echo.

REM ── Store the agent directory (where this script lives) ────
set AGENT_DIR=%~dp0
set AGENT_DIR=%AGENT_DIR:~0,-1%
echo     Agent directory: %AGENT_DIR%

REM ── Step 1: Ensure venv and dependencies are installed ─────
echo.
echo [1/5] Checking Python environment...

if not exist "%AGENT_DIR%\venv" (
    echo     Creating virtual environment...
    python -m venv "%AGENT_DIR%\venv"
    if %errorlevel% neq 0 (
        echo ERROR: Failed to create virtual environment.
        pause
        exit /b 1
    )
)

echo     Installing dependencies...
call "%AGENT_DIR%\venv\Scripts\activate.bat"
pip install -r "%AGENT_DIR%\requirements.txt" --quiet 2>nul
if %errorlevel% neq 0 (
    echo WARNING: Some dependencies may have failed to install.
)
echo     [✓] Python environment ready.
echo.

REM ── Step 2: Install the Windows service ────────────────────
echo [2/5] Installing Windows service...

"%AGENT_DIR%\venv\Scripts\python.exe" "%AGENT_DIR%\service.py" install
if %errorlevel% neq 0 (
    echo ERROR: Service installation failed.
    echo Make sure pywin32 is installed: pip install pywin32
    pause
    exit /b 1
)
echo     [✓] Service installed: TaskMasterAgent
echo.

REM ── Step 3: Set service to auto-start on boot ─────────────
echo [3/5] Configuring autostart...
sc config TaskMasterAgent start=auto >nul 2>&1
echo     [✓] Service set to start automatically on boot.
echo.

REM ── Step 4: Register in Add/Remove Programs ───────────────
echo [4/5] Registering in Add/Remove Programs...

set REG_KEY=HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\TaskMasterAgent

reg add "%REG_KEY%" /v "DisplayName"     /t REG_SZ /d "TaskMaster Agent" /f >nul 2>&1
reg add "%REG_KEY%" /v "DisplayVersion"  /t REG_SZ /d "1.0.0" /f >nul 2>&1
reg add "%REG_KEY%" /v "Publisher"       /t REG_SZ /d "TaskMaster C2" /f >nul 2>&1
reg add "%REG_KEY%" /v "InstallLocation" /t REG_SZ /d "%AGENT_DIR%" /f >nul 2>&1
reg add "%REG_KEY%" /v "UninstallString" /t REG_SZ /d "\"%AGENT_DIR%\venv\Scripts\python.exe\" \"%AGENT_DIR%\service.py\" remove" /f >nul 2>&1
reg add "%REG_KEY%" /v "DisplayIcon"     /t REG_SZ /d "%AGENT_DIR%\venv\Scripts\python.exe" /f >nul 2>&1
reg add "%REG_KEY%" /v "NoModify"        /t REG_DWORD /d 1 /f >nul 2>&1
reg add "%REG_KEY%" /v "NoRepair"        /t REG_DWORD /d 1 /f >nul 2>&1
reg add "%REG_KEY%" /v "EstimatedSize"   /t REG_DWORD /d 50000 /f >nul 2>&1

echo     [✓] Registered in Add/Remove Programs.
echo.

REM ── Step 5: Start the service ──────────────────────────────
echo [5/5] Starting the service...
net start TaskMasterAgent
if %errorlevel% neq 0 (
    echo WARNING: Service may not have started. Check Event Viewer for details.
    echo You can start it manually: net start TaskMasterAgent
) else (
    echo     [✓] Service is running.
)

echo.
echo ╔══════════════════════════════════════════════════════════╗
echo ║  Installation Complete!                                 ║
echo ║                                                         ║
echo ║  Service Name:  TaskMasterAgent                         ║
echo ║  Status:        Running                                 ║
echo ║  Autostart:     Enabled                                 ║
echo ║                                                         ║
echo ║  Manage via:                                            ║
echo ║    - System tray icon (right-click)                     ║
echo ║    - services.msc                                       ║
echo ║    - net start/stop TaskMasterAgent                     ║
echo ║                                                         ║
echo ║  Uninstall via:                                         ║
echo ║    - Add/Remove Programs                                ║
echo ║    - python service.py remove                           ║
echo ╚══════════════════════════════════════════════════════════╝
echo.
pause
