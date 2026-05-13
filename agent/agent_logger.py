"""
agent_logger.py — Robust File-Based Logging for TaskMaster Agent

Sets up dual-output logging:
  - Console: INFO level for operator visibility
  - File:    DEBUG level for full diagnostics (captures everything)

Log files are stored in a 'logs/' subdirectory next to the agent script.
Files auto-rotate at midnight and only keep today's log (backupCount=1),
so logs are automatically replaced every 24 hours.

Usage:
    from agent_logger import setup_logging
    logger = setup_logging()
"""

import os
import sys
import logging
from logging.handlers import TimedRotatingFileHandler
from datetime import datetime


def get_agent_directory():
    """
    Returns the absolute path to the agent's root directory.
    This is important because Windows services run from C:\\Windows\\System32,
    so we need to resolve paths relative to the actual script location.
    """
    # Use the directory where this script file lives, not the current working dir
    return os.path.dirname(os.path.abspath(__file__))


def get_log_directory():
    """
    Returns the absolute path to the logs directory, creating it if needed.
    Logs live in agent/logs/ alongside the agent scripts.
    """
    log_directory = os.path.join(get_agent_directory(), "logs")

    # Create the logs directory if it doesn't exist
    if not os.path.exists(log_directory):
        os.makedirs(log_directory, exist_ok=True)

    return log_directory


def get_log_file_path():
    """Returns the full path to the current log file."""
    return os.path.join(get_log_directory(), "agent.log")


def setup_logging(log_level_console=logging.INFO, log_level_file=logging.DEBUG):
    """
    Configure the root logger with both console and file handlers.

    Console handler: Shows INFO and above for operator visibility.
    File handler:    Captures DEBUG and above for full diagnostics.
                     Rotates at midnight, keeps only 1 day of history.

    Returns the configured root logger for the taskmaster.agent namespace.
    """
    # Define the log format — same for both handlers
    log_format = "%(asctime)s [%(name)s] %(levelname)s: %(message)s"
    date_format = "%Y-%m-%d %H:%M:%S"
    formatter = logging.Formatter(log_format, datefmt=date_format)

    # Get the root taskmaster logger (all child loggers inherit this config)
    root_logger = logging.getLogger("taskmaster")
    root_logger.setLevel(logging.DEBUG)  # Allow all levels through to handlers

    # Prevent duplicate handlers if setup_logging is called more than once
    if root_logger.handlers:
        root_logger.handlers.clear()

    # ── Console Handler ─────────────────────────────────────────
    # Shows INFO and above so the operator can see key events
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(log_level_console)
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)

    # ── File Handler with 24-Hour Rotation ──────────────────────
    # Captures DEBUG and above for full diagnostics
    # Rotates at midnight, keeps only today's log + 1 backup
    log_file_path = get_log_file_path()

    try:
        file_handler = TimedRotatingFileHandler(
            filename=log_file_path,
            when="midnight",         # Rotate at midnight each day
            interval=1,              # Every 1 day
            backupCount=1,           # Keep only 1 previous day's log
            encoding="utf-8",
            delay=False              # Open the file immediately
        )
        file_handler.setLevel(log_level_file)
        file_handler.setFormatter(formatter)

        # Name the rotated file with a date suffix like agent.log.2026-05-01
        file_handler.suffix = "%Y-%m-%d"

        root_logger.addHandler(file_handler)

        # Log where we're writing to (useful for debugging path issues in services)
        root_logger.debug(f"Log file initialized: {log_file_path}")
        root_logger.debug(f"Log rotation: midnight, keeping 1 backup")

    except (OSError, PermissionError) as error:
        # If we can't write to the log file (permissions, locked, etc.),
        # fall back to console-only logging
        root_logger.warning(f"Could not create log file at {log_file_path}: {error}")
        root_logger.warning("Falling back to console-only logging")

    return logging.getLogger("taskmaster.agent")


def get_log_content():
    """
    Read and return the full contents of the current log file.
    Used by the 'Push Logs' feature to upload logs to the server.
    Returns the log text as a string, or an empty string if no log exists.
    """
    log_file_path = get_log_file_path()

    if not os.path.exists(log_file_path):
        return ""

    try:
        with open(log_file_path, "r", encoding="utf-8") as log_file:
            return log_file.read()
    except (OSError, PermissionError) as error:
        logging.getLogger("taskmaster.agent").error(f"Could not read log file: {error}")
        return ""


def purge_local_logs():
    """
    Truncate the current log file after a successful push to the server.
    This clears the local log content while keeping the file open for
    continued writing.
    """
    log_file_path = get_log_file_path()

    if not os.path.exists(log_file_path):
        return True

    try:
        # Truncate the file by opening in write mode
        with open(log_file_path, "w", encoding="utf-8") as log_file:
            log_file.write("")

        logging.getLogger("taskmaster.agent").info("Local logs purged after successful push")
        return True

    except (OSError, PermissionError) as error:
        logging.getLogger("taskmaster.agent").error(f"Could not purge log file: {error}")
        return False
