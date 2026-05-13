"""
hardware_monitor.py — System Telemetry Collector
Collects CPU, RAM, GPU, and Disk metrics from the local machine.
Works on both Windows and Linux by auto-detecting the OS for disk paths.
Also provides network interface detection for agent callback URL discovery.
"""

import os
import socket
import logging

import psutil

# GPUtil is optional — only available on systems with NVIDIA GPUs
try:
    import GPUtil
except ImportError:
    GPUtil = None

logger = logging.getLogger("taskmaster.hardware")


def get_hardware_metrics() -> dict:
    """
    Collects a snapshot of system hardware utilization.
    Returns a dictionary matching the AgentHardware Pydantic model.
    """

    # ── CPU Usage ───────────────────────────────────────────────
    # Short interval so we don't block the heartbeat loop
    cpu_percent = psutil.cpu_percent(interval=0.1)

    # ── RAM Usage ───────────────────────────────────────────────
    ram = psutil.virtual_memory()
    ram_total_mb = ram.total / (1024 * 1024)
    ram_used_mb = ram.used / (1024 * 1024)

    # ── Disk Usage ──────────────────────────────────────────────
    # Use the appropriate root path for the current operating system
    if os.name == "nt":
        # Windows — use the C: drive as the primary disk
        disk_path = "C:\\"
    else:
        # Linux / macOS — use the root filesystem
        disk_path = "/"

    try:
        disk = psutil.disk_usage(disk_path)
        disk_total_mb = disk.total / (1024 * 1024)
        disk_free_mb = disk.free / (1024 * 1024)
    except Exception as error:
        logger.warning(f"Could not read disk usage for {disk_path}: {error}")
        disk_total_mb = 0
        disk_free_mb = 0

    # ── GPU Detection ───────────────────────────────────────────
    gpu_available = False
    gpu_details = []

    if GPUtil:
        try:
            gpus = GPUtil.getGPUs()
            if gpus:
                gpu_available = True
                for gpu in gpus:
                    gpu_details.append({
                        "id": gpu.id,
                        "name": gpu.name,
                        "load": round(gpu.load * 100, 1),
                        "memoryTotal": gpu.memoryTotal,
                        "memoryUsed": gpu.memoryUsed,
                        "memoryFree": gpu.memoryFree,
                        "temperature": gpu.temperature
                    })
        except Exception as error:
            logger.debug(f"GPU detection failed (non-critical): {error}")

    return {
        "cpu_percent": round(cpu_percent, 2),
        "ram_total_mb": round(ram_total_mb, 2),
        "ram_used_mb": round(ram_used_mb, 2),
        "disk_total_mb": round(disk_total_mb, 2),
        "disk_free_mb": round(disk_free_mb, 2),
        "gpu_available": gpu_available,
        "gpu_details": gpu_details
    }


def get_local_ip() -> str:
    """
    Detects the local IP address that would be used to reach the TaskMaster.
    Uses a dummy UDP connection to determine the preferred outbound interface.
    Returns the IP as a string, or '127.0.0.1' if detection fails.
    """
    try:
        # Create a dummy UDP socket and connect to an external address.
        # We don't actually send data — this just triggers the OS to
        # select the correct network interface.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe_socket:
            probe_socket.connect(("8.8.8.8", 80))
            local_ip = probe_socket.getsockname()[0]
        return local_ip
    except Exception:
        return "127.0.0.1"
