"""
service.py — TaskMaster Agent Windows Service Wrapper

Wraps the agent's main loop as a proper Windows service using pywin32.
This allows the agent to:
  - Run in the background without a logged-in user
  - Start automatically on boot
  - Be controlled via services.msc, net start/stop, or the tray menu

Usage (run as Administrator):
    python service.py install    — Install the Windows service
    python service.py start      — Start the service
    python service.py stop       — Stop the service
    python service.py remove     — Uninstall the service
    python service.py restart    — Restart the service

The service runs the same agent loop as running agent.py directly,
but uses absolute paths and runs under the LocalSystem account.
"""

import os
import sys
import logging

# ── Resolve the agent directory for absolute path references ────
# Services start from C:\Windows\System32, so all paths must be absolute
AGENT_DIRECTORY = os.path.dirname(os.path.abspath(__file__))

# Add the agent directory to the Python path so imports work
if AGENT_DIRECTORY not in sys.path:
    sys.path.insert(0, AGENT_DIRECTORY)

_PYWIN32_AVAILABLE = False
try:
    import win32serviceutil
    import win32service
    import win32event
    import servicemanager
    _PYWIN32_AVAILABLE = True
except ImportError:
    logging.getLogger("taskmaster.service").warning(
        "pywin32 not installed - Windows service features disabled. "
        "Install with: pip install pywin32"
    )


if _PYWIN32_AVAILABLE:
    _ServiceBase = win32serviceutil.ServiceFramework
else:
    _ServiceBase = object


class TaskMasterAgentService(_ServiceBase):
    """
    Windows service wrapper for the TaskMaster Agent.
    Manages the agent lifecycle (start, stop, restart) as a system service.
    """

    # Service identity — these appear in services.msc and the registry
    _svc_name_ = "TaskMasterAgent"
    _svc_display_name_ = "TaskMaster Agent"
    _svc_description_ = (
        "TaskMaster C2 Agent — Collects hardware telemetry, "
        "polls for AI tasks, and executes Ollama inference. "
        "Part of the TaskMaster distributed AI orchestration system."
    )

    # Start automatically on boot
    _svc_start_type_ = win32service.SERVICE_AUTO_START if _PYWIN32_AVAILABLE else 2

    def __init__(self, args):
        """Initialize the service and create a stop event."""
        win32serviceutil.ServiceFramework.__init__(self, args)

        # Create a Windows event object for signaling stop
        self.stop_event = win32event.CreateEvent(None, 0, 0, None)

        # Log to the Windows Event Log during init
        servicemanager.LogInfoMsg(f"TaskMaster Agent service initializing...")

    def SvcStop(self):
        """
        Called when the service receives a stop command.
        Sets the running flag to False for a clean shutdown.
        """
        # Report that we're stopping
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
        servicemanager.LogInfoMsg("TaskMaster Agent service stopping...")

        # Signal the agent loop to exit
        try:
            import agent
            agent.running = False
            agent.force_refresh_event.set()  # Wake the sleep loop
        except Exception as error:
            servicemanager.LogWarningMsg(f"Error during stop signal: {error}")

        # Set the stop event
        win32event.SetEvent(self.stop_event)

    def SvcDoRun(self):
        """
        Called when the service starts. This is the main entry point.
        Configures the environment and launches the agent loop.
        """
        # Report that we're starting
        servicemanager.LogInfoMsg("TaskMaster Agent service starting...")
        self.ReportServiceStatus(win32service.SERVICE_START_PENDING)

        try:
            # Change to the agent directory so relative paths work
            os.chdir(AGENT_DIRECTORY)

            # Load the .env file from the agent directory
            from dotenv import load_dotenv
            env_path = os.path.join(AGENT_DIRECTORY, ".env")
            load_dotenv(env_path)

            # Set up file-based logging (the service can't use console output)
            from agent_logger import setup_logging
            service_logger = setup_logging(log_level_console=logging.WARNING)
            service_logger.info(f"Service started from: {AGENT_DIRECTORY}")
            service_logger.info(f"Python executable: {sys.executable}")

            # Report that we're now running
            self.ReportServiceStatus(win32service.SERVICE_RUNNING)

            # Import and run the agent loop
            # Note: agent.py must be in the same directory as service.py
            import agent
            agent.run_agent_loop()

        except Exception as error:
            servicemanager.LogErrorMsg(f"TaskMaster Agent service failed: {error}")
            self.ReportServiceStatus(win32service.SERVICE_STOPPED)
            raise

        # Report clean stop
        servicemanager.LogInfoMsg("TaskMaster Agent service stopped cleanly.")
        self.ReportServiceStatus(win32service.SERVICE_STOPPED)


def is_service_installed():
    """Check if the TaskMaster Agent service is currently installed."""
    if not _PYWIN32_AVAILABLE:
        return False
    try:
        import win32service
        manager = win32service.OpenSCManager(None, None, win32service.SC_MANAGER_CONNECT)
        try:
            service = win32service.OpenService(
                manager, "TaskMasterAgent", win32service.SERVICE_QUERY_STATUS
            )
            win32service.CloseServiceHandle(service)
            return True
        except Exception:
            return False
        finally:
            win32service.CloseServiceHandle(manager)
    except Exception:
        return False


def get_service_status():
    """
    Query the current status of the TaskMaster Agent service.
    Returns a string: 'running', 'stopped', 'starting', 'stopping', or 'not_installed'.
    """
    if not _PYWIN32_AVAILABLE:
        return "not_installed"
    try:
        import win32service
        manager = win32service.OpenSCManager(None, None, win32service.SC_MANAGER_CONNECT)
        try:
            service = win32service.OpenService(
                manager, "TaskMasterAgent", win32service.SERVICE_QUERY_STATUS
            )
            status = win32service.QueryServiceStatus(service)
            win32service.CloseServiceHandle(service)

            # status[1] is the dwCurrentState
            state_map = {
                win32service.SERVICE_RUNNING: "running",
                win32service.SERVICE_STOPPED: "stopped",
                win32service.SERVICE_START_PENDING: "starting",
                win32service.SERVICE_STOP_PENDING: "stopping",
                win32service.SERVICE_PAUSED: "paused",
            }
            return state_map.get(status[1], "unknown")
        except Exception:
            return "not_installed"
        finally:
            win32service.CloseServiceHandle(manager)
    except Exception:
        return "not_installed"


def is_autostart_enabled():
    """Check if the service is set to start automatically on boot."""
    if not _PYWIN32_AVAILABLE:
        return False
    try:
        import win32service
        manager = win32service.OpenSCManager(None, None, win32service.SC_MANAGER_CONNECT)
        try:
            service = win32service.OpenService(
                manager, "TaskMasterAgent", win32service.SERVICE_QUERY_CONFIG
            )
            config = win32service.QueryServiceConfig(service)
            win32service.CloseServiceHandle(service)
            # config[1] is the dwStartType
            return config[1] == win32service.SERVICE_AUTO_START
        except Exception:
            return False
        finally:
            win32service.CloseServiceHandle(manager)
    except Exception:
        return False


def start_service():
    """Start the TaskMaster Agent service. Requires admin privileges."""
    try:
        import subprocess
        result = subprocess.run(
            ["net", "start", "TaskMasterAgent"],
            capture_output=True, text=True, timeout=30,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        )
        return result.returncode == 0, result.stdout.strip() or result.stderr.strip()
    except Exception as error:
        return False, str(error)


def stop_service():
    """Stop the TaskMaster Agent service. Requires admin privileges."""
    try:
        import subprocess
        result = subprocess.run(
            ["net", "stop", "TaskMasterAgent"],
            capture_output=True, text=True, timeout=30,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        )
        return result.returncode == 0, result.stdout.strip() or result.stderr.strip()
    except Exception as error:
        return False, str(error)


def set_autostart(enabled=True):
    """
    Set the service start type to Automatic or Manual.
    Requires admin privileges.
    """
    try:
        import subprocess
        start_type = "auto" if enabled else "demand"
        result = subprocess.run(
            ["sc", "config", "TaskMasterAgent", f"start={start_type}"],
            capture_output=True, text=True, timeout=10,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        )
        return result.returncode == 0
    except Exception:
        return False


# ── Entry point for service management commands ────────────────
if __name__ == "__main__":
    if not _PYWIN32_AVAILABLE:
        print("ERROR: pywin32 is required for Windows service support.")
        print("Install it with: pip install pywin32")
        sys.exit(1)
    if len(sys.argv) == 1:
        # If run without arguments, try to start as a service
        # (this is what Windows calls when starting the service)
        servicemanager.Initialize()
        servicemanager.PrepareToHostSingle(TaskMasterAgentService)
        servicemanager.StartServiceCtrlDispatcher()
    else:
        # Handle install/remove/start/stop/restart commands
        win32serviceutil.HandleCommandLine(TaskMasterAgentService)
