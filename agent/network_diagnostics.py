"""
network_diagnostics.py — Network Testing and Tracing for TaskMaster Agent

Provides a suite of connectivity tests to diagnose connection issues
between the agent and the TaskMaster server. Tests include:
  - DNS resolution
  - TCP port connectivity
  - HTTP health check
  - API key authentication test
  - Traceroute (Windows tracert)

Results are returned as a formatted diagnostic report that can be
displayed in a popup window or pushed to the server logs.
"""

import os
import sys
import socket
import logging
import subprocess
import requests
import time
from datetime import datetime

logger = logging.getLogger("taskmaster.network")


def test_dns_resolution(hostname):
    """
    Test if the given hostname can be resolved to an IP address.
    Returns a dict with success status, resolved IP, and response time.
    """
    logger.debug(f"Testing DNS resolution for: {hostname}")
    start_time = time.time()

    try:
        ip_address = socket.gethostbyname(hostname)
        elapsed_ms = round((time.time() - start_time) * 1000, 1)
        logger.debug(f"DNS resolved {hostname} → {ip_address} in {elapsed_ms}ms")
        return {
            "test": "DNS Resolution",
            "target": hostname,
            "success": True,
            "result": ip_address,
            "time_ms": elapsed_ms,
            "message": f"✅ {hostname} → {ip_address} ({elapsed_ms}ms)"
        }
    except socket.gaierror as error:
        elapsed_ms = round((time.time() - start_time) * 1000, 1)
        logger.debug(f"DNS resolution failed for {hostname}: {error}")
        return {
            "test": "DNS Resolution",
            "target": hostname,
            "success": False,
            "result": None,
            "time_ms": elapsed_ms,
            "message": f"❌ {hostname} — DNS resolution failed: {error}"
        }


def test_tcp_connectivity(host, port, timeout=5):
    """
    Test raw TCP connectivity to a host:port combination.
    This verifies the port is open and accepting connections,
    independent of HTTP or application-level protocols.
    """
    logger.debug(f"Testing TCP connectivity to {host}:{port}")
    start_time = time.time()

    try:
        sock = socket.create_connection((host, port), timeout=timeout)
        sock.close()
        elapsed_ms = round((time.time() - start_time) * 1000, 1)
        logger.debug(f"TCP connection to {host}:{port} succeeded in {elapsed_ms}ms")
        return {
            "test": "TCP Connectivity",
            "target": f"{host}:{port}",
            "success": True,
            "time_ms": elapsed_ms,
            "message": f"✅ TCP {host}:{port} — connected ({elapsed_ms}ms)"
        }
    except (socket.timeout, ConnectionRefusedError, OSError) as error:
        elapsed_ms = round((time.time() - start_time) * 1000, 1)
        logger.debug(f"TCP connection to {host}:{port} failed: {error}")
        return {
            "test": "TCP Connectivity",
            "target": f"{host}:{port}",
            "success": False,
            "time_ms": elapsed_ms,
            "message": f"❌ TCP {host}:{port} — {error}"
        }


def test_http_health(url, timeout=5):
    """
    Test HTTP connectivity by hitting the root health endpoint.
    Verifies the web server is responding with valid content.
    """
    logger.debug(f"Testing HTTP health at: {url}")
    start_time = time.time()

    try:
        response = requests.get(url, timeout=timeout)
        elapsed_ms = round((time.time() - start_time) * 1000, 1)
        success = response.status_code == 200

        if success:
            logger.debug(f"HTTP health check passed: {response.status_code} in {elapsed_ms}ms")
            return {
                "test": "HTTP Health Check",
                "target": url,
                "success": True,
                "status_code": response.status_code,
                "time_ms": elapsed_ms,
                "message": f"✅ HTTP {url} — {response.status_code} OK ({elapsed_ms}ms)"
            }
        else:
            logger.debug(f"HTTP health check returned non-200: {response.status_code}")
            return {
                "test": "HTTP Health Check",
                "target": url,
                "success": False,
                "status_code": response.status_code,
                "time_ms": elapsed_ms,
                "message": f"⚠️  HTTP {url} — returned {response.status_code} ({elapsed_ms}ms)"
            }
    except requests.exceptions.RequestException as error:
        elapsed_ms = round((time.time() - start_time) * 1000, 1)
        logger.debug(f"HTTP health check failed: {error}")
        return {
            "test": "HTTP Health Check",
            "target": url,
            "success": False,
            "status_code": None,
            "time_ms": elapsed_ms,
            "message": f"❌ HTTP {url} — {error}"
        }


def test_api_authentication(url, api_key, timeout=5):
    """
    Test that the API key is accepted by the TaskMaster server.
    Sends a lightweight GET to /api/status with the X-API-Key header.
    """
    logger.debug(f"Testing API authentication at: {url}/api/status")
    start_time = time.time()

    try:
        response = requests.get(
            f"{url}/api/status",
            headers={"X-API-Key": api_key},
            timeout=timeout
        )
        elapsed_ms = round((time.time() - start_time) * 1000, 1)

        if response.status_code == 200:
            logger.debug(f"API authentication succeeded in {elapsed_ms}ms")
            return {
                "test": "API Authentication",
                "target": f"{url}/api/status",
                "success": True,
                "status_code": response.status_code,
                "time_ms": elapsed_ms,
                "message": f"✅ API auth accepted — key is valid ({elapsed_ms}ms)"
            }
        elif response.status_code == 403:
            logger.debug(f"API authentication rejected — invalid key")
            return {
                "test": "API Authentication",
                "target": f"{url}/api/status",
                "success": False,
                "status_code": 403,
                "time_ms": elapsed_ms,
                "message": f"❌ API auth rejected — invalid API key"
            }
        else:
            return {
                "test": "API Authentication",
                "target": f"{url}/api/status",
                "success": False,
                "status_code": response.status_code,
                "time_ms": elapsed_ms,
                "message": f"⚠️  API returned unexpected status: {response.status_code}"
            }
    except requests.exceptions.RequestException as error:
        elapsed_ms = round((time.time() - start_time) * 1000, 1)
        return {
            "test": "API Authentication",
            "target": f"{url}/api/status",
            "success": False,
            "time_ms": elapsed_ms,
            "message": f"❌ API auth test failed — {error}"
        }


def trace_route(hostname, max_hops=15):
    """
    Run a traceroute to the given hostname using the system's tracert command.
    Returns the traceroute output as a string.
    Only runs on Windows; returns a placeholder on other platforms.
    """
    logger.debug(f"Running traceroute to: {hostname}")

    if sys.platform != "win32":
        return "Traceroute is only supported on Windows in this version."

    try:
        result = subprocess.run(
            ["tracert", "-d", "-h", str(max_hops), "-w", "1000", hostname],
            capture_output=True, text=True, timeout=60,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        output = result.stdout.strip()
        logger.debug(f"Traceroute completed ({len(output)} chars)")
        return output if output else "Traceroute returned no output."
    except subprocess.TimeoutExpired:
        logger.debug("Traceroute timed out after 60 seconds")
        return "Traceroute timed out after 60 seconds."
    except FileNotFoundError:
        return "tracert command not found."
    except Exception as error:
        logger.error(f"Traceroute error: {error}")
        return f"Traceroute failed: {error}"


def test_ollama_connectivity(ollama_url=None):
    """
    Test connectivity to the local Ollama instance.
    Checks if Ollama's API is reachable and responding.
    """
    url = ollama_url or os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
    logger.debug(f"Testing Ollama connectivity at: {url}")
    start_time = time.time()

    try:
        response = requests.get(f"{url}/api/tags", timeout=3)
        elapsed_ms = round((time.time() - start_time) * 1000, 1)

        if response.status_code == 200:
            models = response.json().get("models", [])
            return {
                "test": "Ollama Connectivity",
                "target": url,
                "success": True,
                "time_ms": elapsed_ms,
                "message": f"✅ Ollama at {url} — running, {len(models)} models installed ({elapsed_ms}ms)"
            }
        else:
            return {
                "test": "Ollama Connectivity",
                "target": url,
                "success": False,
                "time_ms": elapsed_ms,
                "message": f"⚠️  Ollama at {url} — responded with {response.status_code}"
            }
    except requests.exceptions.RequestException as error:
        elapsed_ms = round((time.time() - start_time) * 1000, 1)
        return {
            "test": "Ollama Connectivity",
            "target": url,
            "success": False,
            "time_ms": elapsed_ms,
            "message": f"❌ Ollama at {url} — not reachable ({error.__class__.__name__})"
        }


def run_full_diagnostic(server_url, api_key, include_traceroute=False):
    """
    Run the complete diagnostic suite and return a formatted report.
    Tests are run in order of dependency: DNS → TCP → HTTP → Auth → Ollama.

    Args:
        server_url:         The TaskMaster server URL (e.g. http://127.0.0.1:8000)
        api_key:            The API key to test authentication
        include_traceroute: Whether to include a traceroute (slow, ~30s)

    Returns:
        A formatted multi-line string report suitable for display or logging.
    """
    logger.info("Starting full network diagnostic...")
    report_lines = []
    results = []

    # Header
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    report_lines.append(f"TaskMaster Network Diagnostic Report")
    report_lines.append(f"Generated: {timestamp}")
    report_lines.append(f"Server: {server_url}")
    report_lines.append("=" * 50)

    # Parse the hostname and port from the server URL
    from urllib.parse import urlparse
    parsed = urlparse(server_url)
    hostname = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)

    # Test 1: DNS Resolution (skip for IP addresses)
    if not hostname.replace(".", "").isdigit():
        dns_result = test_dns_resolution(hostname)
        results.append(dns_result)
        report_lines.append(dns_result["message"])
    else:
        report_lines.append(f"⏭️  DNS — skipped (direct IP: {hostname})")

    # Test 2: TCP Connectivity
    tcp_result = test_tcp_connectivity(hostname, port)
    results.append(tcp_result)
    report_lines.append(tcp_result["message"])

    # Test 3: HTTP Health Check
    http_result = test_http_health(server_url)
    results.append(http_result)
    report_lines.append(http_result["message"])

    # Test 4: API Authentication
    auth_result = test_api_authentication(server_url, api_key)
    results.append(auth_result)
    report_lines.append(auth_result["message"])

    # Test 5: Ollama Connectivity
    ollama_result = test_ollama_connectivity()
    results.append(ollama_result)
    report_lines.append(ollama_result["message"])

    # Summary
    passed = sum(1 for r in results if r["success"])
    total = len(results)
    report_lines.append("=" * 50)
    report_lines.append(f"Results: {passed}/{total} tests passed")

    # Optional traceroute (slow, only if requested)
    if include_traceroute and not hostname.replace(".", "").isdigit():
        report_lines.append("")
        report_lines.append("Traceroute:")
        report_lines.append("-" * 50)
        traceroute_output = trace_route(hostname)
        report_lines.append(traceroute_output)

    full_report = "\n".join(report_lines)

    # Log the full report at debug level
    for line in report_lines:
        logger.debug(f"DIAG: {line}")

    logger.info(f"Diagnostic complete: {passed}/{total} tests passed")
    return full_report
