"""
ollama_installer.py — Ollama Detection, Status, and Auto-Install

Provides functions to:
  - Detect if Ollama is installed on the system (PATH + standard locations)
  - Check if the Ollama server is currently running and responsive
  - Get a full status report (installed, running, version, model count)
  - Download and install Ollama silently from the official source

Used by the system tray context menu to show Ollama status and offer
one-click installation when Ollama is not present.
"""

import os
import sys
import shutil
import logging
import subprocess
import requests
import tempfile
import time

logger = logging.getLogger("taskmaster.ollama.installer")

# Official Ollama download URL for Windows
OLLAMA_DOWNLOAD_URL = "https://ollama.com/download/OllamaSetup.exe"

# Default Ollama API endpoint
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")

# Standard install locations to check on Windows
OLLAMA_INSTALL_PATHS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama", "ollama.exe"),
    os.path.join(os.environ.get("PROGRAMFILES", ""), "Ollama", "ollama.exe"),
    os.path.join(os.environ.get("PROGRAMFILES(X86)", ""), "Ollama", "ollama.exe"),
    os.path.join(os.environ.get("USERPROFILE", ""), "AppData", "Local", "Programs", "Ollama", "ollama.exe"),
]


def is_ollama_in_path():
    """
    Check if 'ollama' or 'ollama.exe' is available in the system PATH.
    Returns the full path if found, None otherwise.
    """
    ollama_path = shutil.which("ollama")
    if ollama_path:
        logger.debug(f"Ollama found in PATH: {ollama_path}")
        return ollama_path
    return None


def find_ollama_executable():
    """
    Search for the Ollama executable in standard install locations.
    Returns the full path to ollama.exe if found, None otherwise.
    Checks PATH first, then standard Windows install directories.
    """
    # First check PATH (fastest)
    path_result = is_ollama_in_path()
    if path_result:
        return path_result

    # Check standard Windows install locations
    for install_path in OLLAMA_INSTALL_PATHS:
        if install_path and os.path.isfile(install_path):
            logger.debug(f"Ollama found at: {install_path}")
            return install_path

    logger.debug("Ollama executable not found in any known location")
    return None


def is_ollama_installed():
    """
    Determine if Ollama is installed on this system.
    Returns True if the executable exists anywhere we'd expect it.
    """
    return find_ollama_executable() is not None


def is_ollama_running():
    """
    Check if the Ollama API server is currently running and responsive.
    Pings the /api/tags endpoint with a short timeout.
    Returns True if Ollama is serving requests.
    """
    try:
        response = requests.get(f"{OLLAMA_URL}/api/tags", timeout=3)
        if response.status_code == 200:
            logger.debug("Ollama server is running and responsive")
            return True
        return False
    except requests.exceptions.RequestException:
        logger.debug("Ollama server is not responding")
        return False


def get_ollama_version():
    """
    Get the installed Ollama version by running 'ollama --version'.
    Returns the version string or 'unknown' if it can't be determined.
    """
    ollama_path = find_ollama_executable()
    if not ollama_path:
        return None

    try:
        result = subprocess.run(
            [ollama_path, "--version"],
            capture_output=True, text=True, timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        )
        # Ollama version output is like "ollama version 0.1.xx"
        version_text = result.stdout.strip()
        if version_text:
            # Extract just the version number
            parts = version_text.split()
            return parts[-1] if parts else version_text
        return "unknown"
    except Exception as error:
        logger.debug(f"Could not get Ollama version: {error}")
        return "unknown"


def get_model_count():
    """
    Get the count of models currently installed in Ollama.
    Returns 0 if Ollama is not running or has no models.
    """
    try:
        response = requests.get(f"{OLLAMA_URL}/api/tags", timeout=3)
        if response.status_code == 200:
            models = response.json().get("models", [])
            return len(models)
        return 0
    except requests.exceptions.RequestException:
        return 0


def get_ollama_status():
    """
    Get a comprehensive status report of the local Ollama installation.
    Returns a dictionary with all relevant status information.
    Used by the tray menu to display Ollama state.
    """
    installed = is_ollama_installed()
    running = is_ollama_running() if installed else False
    version = get_ollama_version() if installed else None
    model_count = get_model_count() if running else 0
    executable_path = find_ollama_executable()

    status = {
        "installed": installed,
        "running": running,
        "version": version,
        "model_count": model_count,
        "executable_path": executable_path,
    }

    logger.debug(f"Ollama status: {status}")
    return status


def install_ollama():
    """
    Download and install Ollama from the official source.
    Downloads OllamaSetup.exe to a temp directory and runs it silently.

    Returns True on successful download + launch, False on failure.
    Note: The actual install may take a minute to complete after this returns.
    """
    logger.info("Starting Ollama installation...")
    logger.info(f"Downloading from: {OLLAMA_DOWNLOAD_URL}")

    try:
        # Create a temp directory for the installer
        temp_directory = tempfile.mkdtemp(prefix="taskmaster_ollama_")
        installer_path = os.path.join(temp_directory, "OllamaSetup.exe")

        # Download the installer with progress logging
        logger.info("Downloading OllamaSetup.exe...")
        response = requests.get(OLLAMA_DOWNLOAD_URL, stream=True, timeout=120)
        response.raise_for_status()

        total_size = int(response.headers.get("content-length", 0))
        downloaded = 0

        with open(installer_path, "wb") as installer_file:
            for chunk in response.iter_content(chunk_size=8192):
                installer_file.write(chunk)
                downloaded += len(chunk)

                # Log progress every ~10MB
                if total_size > 0 and downloaded % (10 * 1024 * 1024) < 8192:
                    percent = (downloaded / total_size) * 100
                    logger.info(f"Download progress: {percent:.0f}% ({downloaded // (1024*1024)}MB)")

        logger.info(f"Download complete: {installer_path} ({downloaded // (1024*1024)}MB)")

        # Run the installer silently
        logger.info("Running OllamaSetup.exe with silent install flag...")
        subprocess.Popen(
            [installer_path, "/SILENT", "/NORESTART"],
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        )

        logger.info("Ollama installer launched. Installation may take 1-2 minutes.")
        logger.info("Ollama will be available after installation completes.")
        return True

    except requests.exceptions.RequestException as error:
        logger.error(f"Failed to download Ollama installer: {error}")
        return False
    except OSError as error:
        logger.error(f"Failed to run Ollama installer: {error}")
        return False
    except Exception as error:
        logger.error(f"Unexpected error during Ollama installation: {error}")
        return False


def wait_for_ollama_startup(timeout_seconds=120, check_interval=5):
    """
    After installing Ollama, wait for it to become responsive.
    Ollama typically starts its server automatically after installation.
    Returns True if Ollama becomes responsive within the timeout.
    """
    logger.info(f"Waiting up to {timeout_seconds}s for Ollama to become responsive...")
    elapsed = 0

    while elapsed < timeout_seconds:
        if is_ollama_running():
            logger.info(f"Ollama is now responsive after {elapsed}s")
            return True

        time.sleep(check_interval)
        elapsed += check_interval
        logger.debug(f"Ollama not yet responsive... ({elapsed}s elapsed)")

    logger.warning(f"Ollama did not become responsive within {timeout_seconds}s")
    return False
