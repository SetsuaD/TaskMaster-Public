"""
agent.py — TaskMaster C2 Agent (Production)
Heartbeats every 30s, polls for tasks, system tray with service/Ollama controls.
If server unreachable: idle mode, retry hourly. Tray refresh wakes immediately.
Tray icon runs on main thread (required for Windows message loop).
"""

import os, sys, time, signal, threading, requests, platform, socket, ctypes, logging
from datetime import datetime, timedelta
from dotenv import load_dotenv

# Resolve agent directory for absolute imports (services run from System32)
AGENT_DIR = os.path.dirname(os.path.abspath(__file__))
if AGENT_DIR not in sys.path:
    sys.path.insert(0, AGENT_DIR)
os.chdir(AGENT_DIR)

load_dotenv(os.path.join(AGENT_DIR, ".env"))

# ── Logging (file-based with 24hr rotation) ────────────────────
from agent_logger import setup_logging, get_log_content, purge_local_logs
logger = setup_logging()

from hardware_monitor import get_hardware_metrics, get_local_ip
from ollama_manager import check_ollama_status, get_installed_models, run_skill, run_chat, pull_model
from ollama_installer import get_ollama_status, install_ollama, wait_for_ollama_startup
from network_diagnostics import run_full_diagnostic

# ── Configuration ───────────────────────────────────────────────
TASKMASTER_URL = os.environ.get("TASKMASTER_URL", "http://127.0.0.1:8000")
AGENT_ID = os.environ.get("AGENT_ID", socket.gethostname())
API_KEY = os.environ.get("API_KEY", "changeme-taskmaster-secret")
SKILLS = os.environ.get("AGENT_SKILLS", "basic_chat").split(",")
CALLBACK_PORT = int(os.environ.get("CALLBACK_PORT", "9000"))
HEARTBEAT_INTERVAL_ONLINE = int(os.environ.get("HEARTBEAT_INTERVAL", "30"))
HEARTBEAT_INTERVAL_IDLE = int(os.environ.get("IDLE_RETRY_INTERVAL", "3600"))
VERSION = "1.0.0"

# ── Shared State ────────────────────────────────────────────────
running = True
connection_status = "starting"
force_refresh_event = threading.Event()
last_heartbeat_time = None
consecutive_failures = 0
tray_icon_ref = None
start_time = datetime.now()

# Pause state
paused = False
pause_until = None        # datetime when pause expires
pause_reason = ""         # optional label

# GUI reference
status_window_ref = None

def handle_shutdown_signal(signum, frame):
    global running
    logger.info(f"Received signal {signum} — shutting down...")
    running = False
    force_refresh_event.set()

signal.signal(signal.SIGINT, handle_shutdown_signal)
signal.signal(signal.SIGTERM, handle_shutdown_signal)


# ═══════════════════════════════════════════════════════════════
# Pause / Resume
# ═══════════════════════════════════════════════════════════════

MAX_PAUSE_HOURS = 4

def pause_agent(hours=1.0):
    """Pause the agent for up to MAX_PAUSE_HOURS hours."""
    global paused, pause_until, pause_reason
    hours = min(hours, MAX_PAUSE_HOURS)
    paused = True
    pause_until = datetime.now() + timedelta(hours=hours)
    pause_reason = f"Paused for {hours}h"
    logger.info(f"Agent PAUSED until {pause_until.strftime('%H:%M:%S')} ({hours}h)")

def resume_agent():
    """Resume the agent immediately."""
    global paused, pause_until, pause_reason
    paused = False
    pause_until = None
    pause_reason = ""
    logger.info("Agent RESUMED")

def check_pause_expiry():
    """Auto-resume if pause timer has expired."""
    global paused
    if paused and pause_until and datetime.now() >= pause_until:
        logger.info("Pause timer expired — auto-resuming")
        resume_agent()

def get_pause_remaining():
    """Return remaining pause time as a string, or empty."""
    if not paused or not pause_until:
        return ""
    remaining = pause_until - datetime.now()
    if remaining.total_seconds() <= 0:
        return ""
    mins = int(remaining.total_seconds() // 60)
    if mins >= 60:
        return f"{mins // 60}h {mins % 60}m"
    return f"{mins}m"


# ═══════════════════════════════════════════════════════════════
# System Tray Icon with Full Context Menu
# ═══════════════════════════════════════════════════════════════

def start_tray_icon():
    """System tray icon with service controls, Ollama status, diagnostics, and log push."""
    global tray_icon_ref
    try:
        import pystray
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        logger.warning("pystray/Pillow not installed — tray disabled")
        return

    def create_icon_image():
        """Generate tray icon — colored circle reflecting connection status."""
        size = 64
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        if paused:
            fill = (245, 158, 11)  # amber for paused
        else:
            colors = {"online": (16,185,129), "idle": (245,158,11),
                      "disconnected": (239,68,68), "starting": (148,163,184)}
            fill = colors.get(connection_status, (148,163,184))
        draw.ellipse([4, 4, size-4, size-4], fill=fill)
        draw.ellipse([4, 4, size-4, size-4], outline=(255,255,255,128), width=2)
        try:
            font = ImageFont.truetype("arial.ttf", 20)
        except (OSError, IOError):
            font = ImageFont.load_default()
        label = "II" if paused else "TM"
        draw.text((size//2, size//2), label, fill=(255,255,255), font=font, anchor="mm")
        return img

    # ── Menu action handlers ────────────────────────────────────

    def on_refresh(icon, item):
        global consecutive_failures
        logger.info("Manual refresh requested from tray")
        consecutive_failures = 0
        force_refresh_event.set()

    def on_quit(icon, item):
        global running
        logger.info("Quit requested from tray")
        running = False
        force_refresh_event.set()
        icon.stop()

    def on_open_status(icon, item):
        """Open the status popup GUI."""
        logger.info("Status window requested from tray")
        try:
            from status_gui import open_status_window
            threading.Thread(target=open_status_window, daemon=True).start()
        except Exception as e:
            logger.error(f"Could not open status window: {e}")

    def on_start_service(icon, item):
        logger.info("Start service requested from tray")
        try:
            from service import start_service
            success, msg = start_service()
            logger.info(f"Start service: {msg}")
            _show_message("Service Start", msg)
        except Exception as e:
            _show_message("Error", f"Could not start service: {e}")

    def on_stop_service(icon, item):
        logger.info("Stop service requested from tray")
        try:
            from service import stop_service
            success, msg = stop_service()
            logger.info(f"Stop service: {msg}")
            _show_message("Service Stop", msg)
        except Exception as e:
            _show_message("Error", f"Could not stop service: {e}")

    def on_toggle_autostart(icon, item):
        logger.info("Toggle autostart requested from tray")
        try:
            from service import is_autostart_enabled, set_autostart
            current = is_autostart_enabled()
            new_state = not current
            success = set_autostart(new_state)
            state_text = "enabled" if new_state else "disabled"
            if success:
                logger.info(f"Autostart {state_text}")
                _show_message("Autostart", f"Autostart {state_text}")
            else:
                _show_message("Error", "Failed to change autostart. Run as Admin.")
        except Exception as e:
            _show_message("Error", f"Autostart toggle failed: {e}")

    def on_install_ollama(icon, item):
        logger.info("Ollama install requested from tray")
        _show_message("Ollama", "Downloading Ollama... This may take a few minutes.")
        def do_install():
            success = install_ollama()
            if success:
                wait_for_ollama_startup(timeout_seconds=120)
                _show_message("Ollama", "Ollama installed successfully!")
            else:
                _show_message("Ollama", "Ollama installation failed. Check logs.")
        threading.Thread(target=do_install, daemon=True).start()

    def on_network_diag(icon, item):
        logger.info("Network diagnostics requested from tray")
        def do_diag():
            report = run_full_diagnostic(TASKMASTER_URL, API_KEY, include_traceroute=False)
            logger.info(f"Diagnostic report:\n{report}")
            _show_message("Network Diagnostics", report)
        threading.Thread(target=do_diag, daemon=True).start()

    def on_push_logs(icon, item):
        logger.info("Push logs requested from tray")
        def do_push():
            push_logs_to_server()
        threading.Thread(target=do_push, daemon=True).start()

    # Pause handlers
    def on_pause_30m(icon, item):
        pause_agent(0.5)
    def on_pause_1h(icon, item):
        pause_agent(1.0)
    def on_pause_2h(icon, item):
        pause_agent(2.0)
    def on_pause_4h(icon, item):
        pause_agent(4.0)
    def on_resume(icon, item):
        resume_agent()

    # ── Dynamic menu text callbacks ─────────────────────────────

    def get_status_text(item):
        if paused:
            remaining = get_pause_remaining()
            return f"[PAUSED] {remaining} remaining"
        labels = {"online": f"[Online] {AGENT_ID}", "idle": "[Idle] server unreachable",
                  "disconnected": "[Disconnected]", "starting": "[Starting...]"}
        return labels.get(connection_status, "Unknown")

    def get_server_text(item):
        return f"Server: {TASKMASTER_URL}"

    def get_heartbeat_text(item):
        if last_heartbeat_time:
            return f"Last heartbeat: {last_heartbeat_time.strftime('%H:%M:%S')}"
        return "Last heartbeat: never"

    def get_service_status_text(item):
        try:
            from service import get_service_status
            status = get_service_status()
            icons = {"running": ">", "stopped": "x", "starting": "...",
                     "stopping": "...", "not_installed": "-"}
            return f"Service: {icons.get(status, '?')} {status}"
        except Exception:
            return "Service: unavailable"

    def get_autostart_checked(item):
        try:
            from service import is_autostart_enabled
            return is_autostart_enabled()
        except Exception:
            return False

    def get_ollama_text(item):
        status = get_ollama_status()
        if status["running"]:
            return f"Ollama: Connected ({status['model_count']} models)"
        elif status["installed"]:
            return "Ollama: Installed (not running)"
        else:
            return "Ollama: Not Installed"

    def is_ollama_not_installed(item):
        return not get_ollama_status()["installed"]

    def is_paused(item):
        return paused

    def is_not_paused(item):
        return not paused

    # ── Build the full context menu ─────────────────────────────

    pause_submenu = pystray.Menu(
        pystray.MenuItem("30 minutes", on_pause_30m),
        pystray.MenuItem("1 hour", on_pause_1h),
        pystray.MenuItem("2 hours", on_pause_2h),
        pystray.MenuItem("4 hours", on_pause_4h),
    )

    menu = pystray.Menu(
        # Status section
        pystray.MenuItem(get_status_text, None, enabled=False),
        pystray.MenuItem(get_server_text, None, enabled=False),
        pystray.MenuItem(get_heartbeat_text, None, enabled=False),
        pystray.Menu.SEPARATOR,
        # Service controls
        pystray.MenuItem(get_service_status_text, None, enabled=False),
        pystray.MenuItem("Start Service", on_start_service),
        pystray.MenuItem("Stop Service", on_stop_service),
        pystray.MenuItem("Autostart on Boot", on_toggle_autostart, checked=get_autostart_checked),
        pystray.Menu.SEPARATOR,
        # Pause controls
        pystray.MenuItem("Pause Agent...", pause_submenu, visible=is_not_paused),
        pystray.MenuItem("Resume Agent", on_resume, visible=is_paused),
        pystray.Menu.SEPARATOR,
        # Ollama section
        pystray.MenuItem(get_ollama_text, None, enabled=False),
        pystray.MenuItem("Install Ollama...", on_install_ollama, visible=is_ollama_not_installed),
        pystray.Menu.SEPARATOR,
        # Tools
        pystray.MenuItem("Network Diagnostics", on_network_diag),
        pystray.MenuItem("Push Logs to Server", on_push_logs),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Open Status Window", on_open_status),
        pystray.MenuItem("Refresh Connection", on_refresh),
        pystray.MenuItem("Quit Agent", on_quit),
    )

    tray_icon_ref = pystray.Icon("TaskMaster Agent", create_icon_image(),
                                  f"TaskMaster Agent - {AGENT_ID}", menu)

    # Background thread to update the icon color periodically
    def update_icon_loop():
        while running:
            try:
                tray_icon_ref.icon = create_icon_image()
            except Exception:
                pass
            time.sleep(5)

    threading.Thread(target=update_icon_loop, daemon=True).start()
    logger.info("System tray icon starting on main thread...")
    try:
        tray_icon_ref.run()  # This blocks on main thread (required for Windows)
    except Exception as e:
        logger.error(f"Tray icon crashed: {e}")
        import traceback
        logger.error(traceback.format_exc())


def _show_message(title, message):
    """Show a Windows message box. Falls back to logging if not on Windows."""
    logger.debug(f"Message [{title}]: {message}")
    if sys.platform == "win32":
        try:
            ctypes.windll.user32.MessageBoxW(0, str(message), f"TaskMaster — {title}", 0x40)
        except Exception:
            pass


# ═══════════════════════════════════════════════════════════════
# Heartbeat, Task Polling, and Communication
# ═══════════════════════════════════════════════════════════════

def get_os_info():
    return f"{platform.system()} {platform.release()}"

def build_heartbeat_payload():
    """Build heartbeat with full hardware specs: CPU, RAM, GPU, Disk."""
    hardware = get_hardware_metrics()
    models = get_installed_models() if check_ollama_status() else []
    local_ip = get_local_ip()
    logger.debug(f"Heartbeat payload — CPU:{hardware['cpu_percent']}% "
                 f"RAM:{hardware['ram_used_mb']:.0f}MB Models:{len(models)}")
    payload = {
        "agent_id": AGENT_ID, "os_info": get_os_info(), "hardware": hardware,
        "skills": SKILLS, "models": models,
        "callback_url": f"http://{local_ip}:{CALLBACK_PORT}" if local_ip else None,
        "ip_address": local_ip,
    }
    # Include pause state so server knows not to assign tasks
    if paused:
        payload["paused"] = True
        payload["pause_remaining"] = get_pause_remaining()
    return payload

def send_heartbeat(payload):
    """POST heartbeat to TaskMaster. Returns True on success."""
    try:
        response = requests.post(f"{TASKMASTER_URL}/api/heartbeat",
                                 json=payload, headers={"X-API-Key": API_KEY}, timeout=10)
        if response.status_code == 200:
            pause_label = " [PAUSED]" if paused else ""
            logger.info(f"Heartbeat sent{pause_label} — CPU:{payload['hardware']['cpu_percent']}% "
                        f"RAM:{payload['hardware']['ram_used_mb']:.0f}/{payload['hardware']['ram_total_mb']:.0f}MB "
                        f"Disk Free:{payload['hardware']['disk_free_mb']:.0f}MB "
                        f"GPU:{'yes' if payload['hardware']['gpu_available'] else 'no'} "
                        f"Models:{len(payload['models'])}")
            return True
        logger.warning(f"Heartbeat rejected: {response.status_code}")
        return False
    except requests.exceptions.ConnectionError:
        logger.error(f"Cannot reach TaskMaster at {TASKMASTER_URL}")
        return False
    except Exception as e:
        logger.error(f"Heartbeat failed: {e}")
        return False

def sync_config():
    """Pull Ollama config from server and preload missing models."""
    try:
        resp = requests.post(f"{TASKMASTER_URL}/api/config/sync",
                             params={"agent_id": AGENT_ID},
                             headers={"X-API-Key": API_KEY}, timeout=10)
        if resp.status_code == 200:
            config = resp.json()
            logger.info(f"Config synced — preload: {config.get('models_to_preload', [])}")
            models_to_preload = config.get("models_to_preload", [])
            if models_to_preload and check_ollama_status():
                installed = get_installed_models()
                for model in models_to_preload:
                    if not any(model in m or m.startswith(model) for m in installed):
                        logger.info(f"Preloading model '{model}'...")
                        pull_model(model)
            return config
        logger.warning(f"Config sync failed: {resp.status_code}")
    except Exception as e:
        logger.error(f"Config sync error: {e}")
    return None

def poll_for_task():
    """Check for assigned tasks and execute if found."""
    try:
        resp = requests.get(f"{TASKMASTER_URL}/api/task/poll",
                            params={"agent_id": AGENT_ID},
                            headers={"X-API-Key": API_KEY}, timeout=5)
        if resp.status_code != 200:
            return
        task_data = resp.json().get("task")
        if task_data:
            execute_task(task_data)
    except requests.exceptions.ConnectionError:
        pass
    except Exception as e:
        logger.error(f"Task poll error: {e}")

def execute_task(task_data):
    """Execute an assigned task via Ollama and report the result.
    
    Supports two task templates:
        - 'ollama_chat': Multi-turn conversation via /api/chat (used by Discord DnD bot)
        - 'basic_chat' / default: Single-prompt completion via /api/generate
    
    Connected to:
        - poll_for_task() when a pending task is found in the agent's queue
        - TaskMaster router which assigns tasks based on weighted scoring
    """
    task_id = task_data.get("task_id", "unknown")
    template = task_data.get("template", "basic_chat")
    params = task_data.get("parameters", {})
    model = task_data.get("preferred_model", "llama3")
    logger.info(f"Executing task {task_id} — template:{template} model:{model}")
    start = time.time()
    try:
        if not check_ollama_status(retries=2, delay=1.0):
            raise RuntimeError("Ollama is not running")

        # Route to the appropriate inference method based on task template
        if template == "ollama_chat":
            # Multi-turn chat mode — requires a messages array in parameters
            messages = params.get("messages", [])
            if not messages:
                raise ValueError("ollama_chat task has no messages array")
            options = params.get("options", None)
            result = run_chat(model_name=model, messages=messages, options=options)
        else:
            # Default single-prompt completion mode
            prompt = params.get("prompt", "")
            if not prompt:
                raise ValueError("Task has no prompt")
            result = run_skill(model_name=model, prompt=prompt)

        elapsed = round(time.time() - start, 2)
        logger.info(f"Task {task_id} completed in {elapsed}s")
        report_task_result(task_id, "completed", output=result, execution_time=elapsed)
    except Exception as e:
        elapsed = round(time.time() - start, 2)
        logger.error(f"Task {task_id} failed: {e}")
        report_task_result(task_id, "failed", error_message=str(e), execution_time=elapsed)

def report_task_result(task_id, status, output=None, error_message=None, execution_time=None):
    """Send task result back to TaskMaster."""
    try:
        payload = {"task_id": task_id, "agent_id": AGENT_ID, "status": status,
                   "output": output, "error": error_message,
                   "execution_time_seconds": execution_time}
        resp = requests.post(f"{TASKMASTER_URL}/api/task/result",
                             json=payload, headers={"X-API-Key": API_KEY}, timeout=10)
        if resp.status_code == 200:
            logger.info(f"Task result for {task_id} reported — {status}")
        else:
            logger.warning(f"Failed to report result: {resp.status_code}")
    except Exception as e:
        logger.error(f"Could not report result for {task_id}: {e}")

def push_logs_to_server():
    """Upload current log file to TaskMaster and purge locally on success."""
    logger.info("Pushing logs to server...")
    log_content = get_log_content()
    if not log_content:
        logger.info("No logs to push")
        _show_message("Push Logs", "No log content to push.")
        return
    try:
        resp = requests.post(f"{TASKMASTER_URL}/api/agent/logs",
                             json={"agent_id": AGENT_ID, "log_content": log_content},
                             headers={"X-API-Key": API_KEY}, timeout=30)
        if resp.status_code == 200:
            purge_local_logs()
            size_kb = len(log_content) // 1024
            logger.info(f"Logs pushed successfully ({size_kb}KB)")
            _show_message("Push Logs", f"Logs pushed successfully ({size_kb}KB). Local logs purged.")
        else:
            logger.warning(f"Log push failed: {resp.status_code}")
            _show_message("Push Logs", f"Server returned {resp.status_code}")
    except Exception as e:
        logger.error(f"Log push error: {e}")
        _show_message("Push Logs", f"Failed: {e}")


# ═══════════════════════════════════════════════════════════════
# Main Agent Loop
# ═══════════════════════════════════════════════════════════════

def run_agent_loop():
    """Main loop: heartbeat → poll → sleep. Adapts interval based on connectivity."""
    global connection_status, consecutive_failures, last_heartbeat_time

    logger.info("=" * 60)
    logger.info("TaskMaster Agent Starting")
    logger.info(f"  Agent ID:     {AGENT_ID}")
    logger.info(f"  Server:       {TASKMASTER_URL}")
    logger.info(f"  OS:           {get_os_info()}")
    logger.info(f"  Skills:       {SKILLS}")
    logger.info(f"  Version:      {VERSION}")
    logger.info(f"  Online rate:  {HEARTBEAT_INTERVAL_ONLINE}s")
    logger.info(f"  Idle retry:   {HEARTBEAT_INTERVAL_IDLE}s")
    logger.info(f"  Agent dir:    {AGENT_DIR}")
    logger.info("=" * 60)

    # Initial config sync
    sync_config()
    heartbeat_count = 0

    while running:
        try:
            # Check if pause has expired
            check_pause_expiry()

            payload = build_heartbeat_payload()
            success = send_heartbeat(payload)

            if success:
                connection_status = "online"
                consecutive_failures = 0
                last_heartbeat_time = datetime.now()

                # Only poll for tasks if NOT paused
                if not paused:
                    poll_for_task()

                heartbeat_count += 1
                if heartbeat_count % 20 == 0:
                    sync_config()
            else:
                consecutive_failures += 1
                if consecutive_failures >= 3:
                    connection_status = "idle"
                    logger.warning(f"Server unreachable ({consecutive_failures}x). "
                                   f"Idle mode — retry in {HEARTBEAT_INTERVAL_IDLE}s")
                else:
                    connection_status = "disconnected"
        except Exception as e:
            logger.error(f"Loop error: {e}")
            consecutive_failures += 1

        # Adaptive sleep — short when online, long when idle
        sleep_time = HEARTBEAT_INTERVAL_IDLE if connection_status == "idle" else HEARTBEAT_INTERVAL_ONLINE
        for _ in range(sleep_time):
            if not running:
                break
            if force_refresh_event.is_set():
                force_refresh_event.clear()
                logger.info("Refresh signal — reconnecting now")
                break
            time.sleep(1)

    logger.info("Agent shut down cleanly.")


# ═══════════════════════════════════════════════════════════════
# Entry Point — Tray on main thread, agent loop on background
# ═══════════════════════════════════════════════════════════════

if __name__ == "__main__":
    # Start the agent loop in a background thread
    agent_thread = threading.Thread(target=run_agent_loop, daemon=True)
    agent_thread.start()

    # Run the tray icon on the main thread (required for Windows message loop)
    # If pystray isn't available, just wait for the agent thread
    try:
        start_tray_icon()
    except Exception as e:
        logger.warning(f"Tray icon failed: {e} — running headless")
        agent_thread.join()
