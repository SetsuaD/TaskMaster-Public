@echo off
REM ══════════════════════════════════════════════════════════════
REM TaskMaster C2 — Root Setup Installer
REM Sets up all prerequisites for the TaskMaster system:
REM   1. Backend Python virtual environment + dependencies
REM   2. Frontend Node.js dependencies
REM   3. Agent Python virtual environment + dependencies
REM   4. Environment configuration files (.env)
REM   5. mTLS certificates for agent authentication
REM
REM Run this script once when deploying to a new system.
REM ══════════════════════════════════════════════════════════════

echo.
echo ╔══════════════════════════════════════════════════════════╗
echo ║         TaskMaster C2 — Setup Installer                 ║
echo ╚══════════════════════════════════════════════════════════╝
echo.

REM ── Step 1: Verify Prerequisites ───────────────────────────
echo [1/7] Checking prerequisites...
echo.

python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo ERROR: Python is not installed or not in PATH.
    echo Please install Python 3.10+ from https://python.org
    pause
    exit /b 1
)
echo        Python:   OK
python --version

node --version >nul 2>&1
if %errorlevel% neq 0 (
    echo ERROR: Node.js is not installed or not in PATH.
    echo Please install Node.js 18+ from https://nodejs.org
    pause
    exit /b 1
)
echo        Node.js:  OK
node --version

docker --version >nul 2>&1
if %errorlevel% neq 0 (
    echo        Docker:   NOT FOUND (optional, needed for production)
    set DOCKER_AVAILABLE=0
) else (
    echo        Docker:   OK
    docker --version
    set DOCKER_AVAILABLE=1
)
echo.

REM ── Step 2: Backend Setup ──────────────────────────────────
echo [2/7] Setting up backend Python environment...

pushd backend
if exist venv (
    echo        Virtual environment already exists. Recreating...
    rmdir /s /q venv
)
python -m venv venv
if %errorlevel% neq 0 (
    echo ERROR: Failed to create backend virtual environment.
    popd
    pause
    exit /b 1
)
call venv\Scripts\activate.bat
pip install --upgrade pip >nul 2>&1
pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo ERROR: Failed to install backend dependencies.
    popd
    pause
    exit /b 1
)
echo        [+] Backend setup complete.
echo.
popd

REM ── Step 3: Frontend Setup ─────────────────────────────────
echo [3/7] Installing frontend dependencies...

pushd frontend
call npm install --silent
if %errorlevel% neq 0 (
    echo ERROR: Failed to install frontend dependencies.
    popd
    pause
    exit /b 1
)
echo        [+] Frontend setup complete.
echo.
popd

REM ── Step 4: Agent Setup ────────────────────────────────────
echo [4/7] Setting up agent Python environment...

pushd agent
if exist venv (
    echo        Virtual environment already exists. Recreating...
    rmdir /s /q venv
)
python -m venv venv
if %errorlevel% neq 0 (
    echo ERROR: Failed to create agent virtual environment.
    popd
    pause
    exit /b 1
)
call venv\Scripts\activate.bat
pip install --upgrade pip >nul 2>&1
pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo WARNING: Some agent dependencies may have failed to install.
)

REM Create the logs directory for the agent
if not exist logs mkdir logs

echo        [+] Agent setup complete.
echo.
popd

REM ── Step 5: Environment Files ──────────────────────────────
echo [5/7] Configuring environment files...

set "NEW_API_KEY=changeme-taskmaster-secret"

REM Root .env
if exist .env (
    echo        Root .env already exists. Skipping root generation.
) else (
    echo        Generating secure API_KEY...
    for /f "usebackq tokens=*" %%a in (`powershell -noprofile -command "[guid]::NewGuid().ToString('N')"`) do set "NEW_API_KEY=%%a"
    
    copy .env.example .env >nul
    
    echo        Would you like to configure a Cloudflare Tunnel for external access? (Y/N^)
    set /p "SETUP_TUNNEL=> "
    set "TUNNEL_TOKEN="
    if /i "!SETUP_TUNNEL!"=="Y" (
        echo        Please enter your Cloudflare Tunnel Token:
        set /p "TUNNEL_TOKEN=> "
    ) else if /i "%SETUP_TUNNEL%"=="Y" (
        echo        Please enter your Cloudflare Tunnel Token:
        set /p "TUNNEL_TOKEN=> "
    )
    
    REM Update the copied .env file using PowerShell
    powershell -noprofile -command "(Get-Content .env) -replace 'API_KEY=changeme-taskmaster-secret', 'API_KEY=%NEW_API_KEY%' | Set-Content .env"
    
    REM The above string replace works if the variable is expanded. In batch it's tricky.
    REM Actually, let's use a simpler powershell script block:
    powershell -noprofile -command "$c = Get-Content .env; $c = $c -replace '^API_KEY=.*', ('API_KEY=' + $env:NEW_API_KEY); if ($env:TUNNEL_TOKEN) { $c = $c -replace '^CLOUDFLARE_TUNNEL_TOKEN=.*', ('CLOUDFLARE_TUNNEL_TOKEN=' + $env:TUNNEL_TOKEN) }; $c | Set-Content .env"
    
    if defined TUNNEL_TOKEN (
        echo        [+] Cloudflare Tunnel token added to .env.
    )
    
    echo        [+] Root .env created from template with generated API_KEY.
)

REM Agent .env
if not exist agent\.env (
    (
        echo # TaskMaster Agent Configuration
        echo # Generated by setup_installer.bat on %date% %time%
        echo.
        echo TASKMASTER_URL=http://127.0.0.1:8000
        echo AGENT_ID=%COMPUTERNAME%
        echo API_KEY=%NEW_API_KEY%
        echo AGENT_SKILLS=basic_chat,summarize
        echo HEARTBEAT_INTERVAL=30
        echo IDLE_RETRY_INTERVAL=3600
        echo OLLAMA_URL=http://127.0.0.1:11434
    ) > agent\.env
    echo        [+] Agent .env created.
) else (
    echo        Agent .env already exists. Skipping.
)

REM Frontend .env
if not exist frontend\.env (
    (
        echo # TaskMaster Frontend Configuration
        echo VITE_API_URL=
        echo VITE_WS_URL=ws://127.0.0.1:8000
        echo VITE_API_KEY=%NEW_API_KEY%
    ) > frontend\.env
    echo        [+] Frontend .env created.
) else (
    echo        Frontend .env already exists. Skipping.
)
echo.

REM ── Step 6: Generate mTLS Certificates ─────────────────────
echo [6/7] Generating mTLS certificates...

pushd backend
call venv\Scripts\activate.bat
python cert_manager.py 2>nul
if %errorlevel% neq 0 (
    echo        [!] Certificate generation skipped (cert_manager.py not ready).
) else (
    echo        [+] Certificates generated in backend\certs\
)
popd
echo.

REM ── Step 7: Verify Installation ────────────────────────────
echo [7/7] Verifying installation...

pushd backend
call venv\Scripts\activate.bat
python -c "import fastapi; print(f'        FastAPI:       {fastapi.__version__}')" 2>nul
python -c "import pydantic_settings; print('        Pydantic:      OK')" 2>nul
python -c "import websockets; print('        WebSockets:    OK')" 2>nul
popd

pushd agent
call venv\Scripts\activate.bat
python -c "import requests; print('        Requests:      OK')" 2>nul
python -c "import pystray; print('        Pystray:       OK')" 2>nul
python -c "import win32serviceutil; print('        PyWin32:       OK')" 2>nul
popd

pushd frontend
node -e "const p=require('./node_modules/react/package.json');console.log('        React:         v'+p.version)" 2>nul
popd

echo.
echo ╔══════════════════════════════════════════════════════════╗
echo ║  Setup Complete!                                        ║
echo ║                                                         ║
echo ║  Quick Start:                                           ║
echo ║    Development:  run_dev.bat                            ║
echo ║    With agent:   run_dev.bat --agent                    ║
echo ║    Agent only:   cd agent ^& run_agent.bat              ║
echo ║    As service:   cd agent ^& install_service.bat (Admin)║
echo ║    Production:   build.bat --deploy                     ║
echo ║                                                         ║
echo ║  Dashboard:  http://localhost:5173 (dev)                 ║
echo ║              http://dashboard.example.com (prod)         ║
echo ║  API Docs:   http://localhost:8000/docs                  ║
echo ╚══════════════════════════════════════════════════════════╝
echo.
pause
