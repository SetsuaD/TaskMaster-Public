@echo off
REM ══════════════════════════════════════════════════════════════
REM TaskMaster — Development Environment Launcher
REM Starts the backend API and frontend dev server simultaneously.
REM Optionally starts the agent for end-to-end testing.
REM
REM Usage:
REM   run_dev.bat             Start API + Frontend
REM   run_dev.bat --agent     Start API + Frontend + Agent
REM   run_dev.bat --sync      Start and push to GitHub on exit
REM ══════════════════════════════════════════════════════════════

echo.
echo ╔══════════════════════════════════════════════════════════╗
echo ║     TaskMaster — Development Mode                       ║
echo ╚══════════════════════════════════════════════════════════╝
echo.

REM ── Ensure backend venv exists ─────────────────────────────
if not exist backend\venv (
    echo [SETUP] Backend virtual environment not found. Creating...
    pushd backend
    python -m venv venv
    call venv\Scripts\activate.bat
    pip install -r requirements.txt --quiet
    popd
    echo     [+] Backend setup complete.
    echo.
)

REM ── Ensure frontend node_modules exists ────────────────────
if not exist frontend\node_modules (
    echo [SETUP] Frontend dependencies not found. Installing...
    pushd frontend
    call npm install --silent
    popd
    echo     [+] Frontend setup complete.
    echo.
)

REM ── Start Backend API ──────────────────────────────────────
echo [START] Backend API (FastAPI + Uvicorn)...
start "TaskMaster API" cmd.exe /c "cd /d %~dp0backend && call venv\Scripts\activate.bat && uvicorn main:app --reload --host 127.0.0.1 --port 8000"

REM ── Start Frontend Dev Server ──────────────────────────────
echo [START] Frontend (Vite Dev Server)...
start "TaskMaster UI" cmd.exe /c "cd /d %~dp0frontend && npm run dev"

REM ── Optionally start the agent ─────────────────────────────
if "%1"=="--agent" (
    echo [START] Agent (Heartbeat + Tray Icon)...
    start "TaskMaster Agent" cmd.exe /c "cd /d %~dp0agent && call venv\Scripts\activate.bat && python agent.py"
)

echo.
echo  Development servers starting...
echo.
echo  API:       http://127.0.0.1:8000
echo  API Docs:  http://127.0.0.1:8000/docs
echo  Dashboard: http://localhost:5173
echo  Agent:     System tray (if --agent flag used)
echo.
echo  Press any key to stop all servers.
pause >nul

REM ── Kill the server processes ──────────────────────────────
echo.
echo [STOP] Shutting down development servers...
taskkill /fi "WINDOWTITLE eq TaskMaster API" /f >nul 2>&1
taskkill /fi "WINDOWTITLE eq TaskMaster UI" /f >nul 2>&1
taskkill /fi "WINDOWTITLE eq TaskMaster Agent" /f >nul 2>&1
echo     [+] All servers stopped.

REM ── Optional: Git Sync ────────────────────────────────────
if "%1"=="--sync" (
    echo.
    echo [SYNC] Pushing to GitHub...
    python git_sync.py "Dev session: %date% %time%"
)

echo.
echo  Development session ended.
pause
