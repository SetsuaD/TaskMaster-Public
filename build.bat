@echo off
REM ══════════════════════════════════════════════════════════════
REM TaskMaster — Build Script
REM Validates prerequisites, builds frontend for production,
REM packages Docker containers, and optionally syncs to GitHub.
REM
REM Usage:
REM   build.bat               Build everything
REM   build.bat --sync        Build and push to GitHub
REM   build.bat --deploy      Build + deploy Docker stack
REM ══════════════════════════════════════════════════════════════

echo.
echo ╔══════════════════════════════════════════════════════════╗
echo ║     TaskMaster — Production Build                       ║
echo ╚══════════════════════════════════════════════════════════╝
echo.

REM ── Pre-Build Validation ───────────────────────────────────
echo [1/5] Checking prerequisites...

python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo ERROR: Python is not installed or not in PATH.
    pause
    exit /b 1
)
echo     [+] Python found

node --version >nul 2>&1
if %errorlevel% neq 0 (
    echo ERROR: Node.js is not installed or not in PATH.
    pause
    exit /b 1
)
echo     [+] Node.js found

docker --version >nul 2>&1
if %errorlevel% neq 0 (
    echo     [!] Docker not found — skipping container build
    set SKIP_DOCKER=1
) else (
    echo     [+] Docker found
)
echo.

REM ── Verify .env exists ─────────────────────────────────────
echo [2/5] Checking configuration...
if not exist .env (
    echo     [!] No .env file found. Copying from .env.example...
    if exist .env.example (
        copy .env.example .env >nul
        echo     [+] .env created — EDIT IT before deploying!
    ) else (
        echo     ERROR: No .env.example found either. Create .env manually.
        pause
        exit /b 1
    )
) else (
    echo     [+] .env found
)
echo.

REM ── Build Frontend ─────────────────────────────────────────
echo [3/5] Building frontend (React + Vite)...
pushd frontend
call npm install --silent 2>nul
call npm run build
if %errorlevel% neq 0 (
    echo ERROR: Frontend build failed.
    popd
    pause
    exit /b 1
)
popd
echo     [+] Frontend built to frontend/dist/
echo.

REM ── Build Docker Containers ────────────────────────────────
if not defined SKIP_DOCKER (
    echo [4/5] Building Docker containers...
    echo     Building: nginx, taskmaster_api, cloudflared
    docker compose build
    if %errorlevel% neq 0 (
        echo ERROR: Docker build failed.
        pause
        exit /b 1
    )
    echo     [+] Docker containers built
) else (
    echo [4/5] Docker build — SKIPPED (Docker not available)
)
echo.

REM ── Deploy (optional) ─────────────────────────────────────
if "%1"=="--deploy" (
    if not defined SKIP_DOCKER (
        echo [5/5] Deploying Docker stack...
        docker compose up -d
        if %errorlevel% neq 0 (
            echo ERROR: Docker deploy failed.
            pause
            exit /b 1
        )
        echo     [+] Stack deployed. Services:
        docker compose ps
    ) else (
        echo [5/5] Deploy — SKIPPED (Docker not available)
    )
) else (
    echo [5/5] Deploy — SKIPPED (use --deploy flag to auto-deploy)
)
echo.

REM ── Optional: Git Sync ────────────────────────────────────
if "%1"=="--sync" (
    echo [SYNC] Pushing to GitHub...
    python git_sync.py "Build: %date% %time%"
    echo     [+] Sync complete
    echo.
)

echo ╔══════════════════════════════════════════════════════════╗
echo ║  Build Complete!                                        ║
echo ║                                                         ║
echo ║  Local dev:    run_dev.bat                              ║
echo ║  Production:   docker compose up -d                     ║
echo ║  Deploy agent: cd agent ^& install_service.bat          ║
echo ║                                                         ║
echo ║  Dashboard:    http://dashboard.example.com             ║
echo ║  API:          http://api.example.com                   ║
echo ╚══════════════════════════════════════════════════════════╝
pause
