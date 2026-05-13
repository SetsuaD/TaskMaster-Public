"""
main.py — TaskMaster C2 API Server
The central FastAPI application that agents heartbeat into, dashboards
connect to via WebSocket, and external clients submit tasks through.

Endpoints:
  GET  /                    — Root health check
  GET  /api/status          — Cluster status (for Docker healthcheck and dashboard header)
  POST /api/heartbeat       — Agents report hardware metrics every 5 seconds
  GET  /api/agents          — List all registered agents with their status
  POST /api/task/submit     — Submit a task for intelligent routing to the best agent
  POST /api/task/result     — Agents report completed task results
  POST /api/config/sync     — Agents pull their Ollama configuration
  WS   /ws/dashboard        — Real-time WebSocket feed for the dashboard
"""

import logging
import uvicorn
from fastapi import FastAPI, HTTPException, Request, Depends, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from typing import Dict

from config import settings
from models import (
    AgentReport, TaskRequest, TaskResponse, TaskResult,
    TaskStatus, AgentConfig, SystemStatus
)
from router import (
    update_agent_status, get_active_agents, get_all_agents,
    route_task, record_task_event, get_system_status, task_history,
    poll_assigned_task, get_task_result
)
from websocket_manager import dashboard_manager

# ── Logging Setup ───────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
logger = logging.getLogger("taskmaster.api")

# ── FastAPI Application ─────────────────────────────────────────
app = FastAPI(
    title="TaskMaster C2 API",
    description="Command and Control API for distributed AI agent orchestration",
    version="1.0.0"
)

# ── CORS Middleware ─────────────────────────────────────────────
# Allows the React frontend to communicate with the API
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ═══════════════════════════════════════════════════════════════
# Authentication Dependency
# ═══════════════════════════════════════════════════════════════

def verify_api_key(request: Request):
    """
    Validates the X-API-Key header against the configured secret.
    Applied to all agent and task endpoints to prevent unauthorized access.
    The dashboard WebSocket uses a query parameter for the key instead.
    """
    api_key = request.headers.get("X-API-Key", "")
    if api_key != settings.api_key:
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


# ═══════════════════════════════════════════════════════════════
# Public Endpoints (no auth required)
# ═══════════════════════════════════════════════════════════════

@app.get("/")
def read_root():
    """Root endpoint — confirms the API is running."""
    return {"status": "TaskMaster C2 API is running", "version": "1.0.0"}


@app.get("/api/status")
def system_status():
    """
    Returns aggregate cluster health metrics.
    Used by Docker healthcheck and the dashboard header bar.
    """
    status = get_system_status(timeout_seconds=settings.agent_timeout_seconds)
    return status


# ═══════════════════════════════════════════════════════════════
# Agent Endpoints (API key required)
# ═══════════════════════════════════════════════════════════════

@app.post("/api/heartbeat", dependencies=[Depends(verify_api_key)])
async def heartbeat(report: AgentReport):
    """
    Agents call this endpoint every 5 seconds to report their
    hardware metrics, installed models, and available skills.
    Triggers a real-time broadcast to all connected dashboards.
    """
    update_agent_status(report)

    # Broadcast updated agent list to all connected dashboard clients
    agents = get_active_agents(timeout_seconds=settings.agent_timeout_seconds)
    # Serialize agents for JSON transmission (Pydantic models to dicts)
    agents_serialized = {
        agent_id: agent_data.model_dump(mode="json")
        for agent_id, agent_data in agents.items()
    }
    status = get_system_status(timeout_seconds=settings.agent_timeout_seconds)

    await dashboard_manager.broadcast_json({
        "type": "agent_update",
        "agents": agents_serialized,
        "system_status": status.model_dump(mode="json")
    })

    return {"status": "received"}


@app.get("/api/agents", dependencies=[Depends(verify_api_key)])
def list_agents():
    """
    Returns all registered agents, including those that have timed out.
    The frontend uses the timestamp to determine online/offline status.
    """
    all_agents = get_all_agents()
    agents_serialized = {
        agent_id: agent_data.model_dump(mode="json")
        for agent_id, agent_data in all_agents.items()
    }
    return {"agents": agents_serialized}


# ═══════════════════════════════════════════════════════════════
# Task Endpoints (API key required)
# ═══════════════════════════════════════════════════════════════

@app.post("/api/task/submit", dependencies=[Depends(verify_api_key)])
async def submit_task(task: TaskRequest):
    """
    Submit a task for routing. TaskMaster scores all online agents
    and assigns the task to the best fit based on hardware resources,
    skills, and model cache state.
    """
    best_agent_id = route_task(task, timeout_seconds=settings.agent_timeout_seconds)

    if not best_agent_id:
        # Task queued — no suitable agent right now
        record_task_event(task.task_id, "none", "pending", "Queued — no suitable agent available")
        return {
            "status": "queued",
            "task_id": task.task_id,
            "message": "No suitable agent available. Task has been queued."
        }

    # Record the routing decision
    record_task_event(task.task_id, best_agent_id, "routed", f"Assigned to {best_agent_id}")

    # Broadcast the task event to dashboards
    await dashboard_manager.broadcast_json({
        "type": "task_event",
        "task_id": task.task_id,
        "agent_id": best_agent_id,
        "status": "routed"
    })

    return TaskResponse(
        task_id=task.task_id,
        agent_id=best_agent_id,
        status=TaskStatus.ROUTED
    )


@app.post("/api/task/result", dependencies=[Depends(verify_api_key)])
async def report_task_result(result: TaskResult):
    """
    Agents call this endpoint when they finish (or fail) a task.
    The result is logged and broadcast to the dashboard.
    The output is also stored in task_results for synchronous clients.
    """
    record_task_event(
        result.task_id,
        result.agent_id,
        result.status.value,
        result.error or "Completed successfully",
        output=result.output  # Pass output through for sync retrieval
    )

    # Broadcast completion to dashboards
    await dashboard_manager.broadcast_json({
        "type": "task_event",
        "task_id": result.task_id,
        "agent_id": result.agent_id,
        "status": result.status.value,
        "output": str(result.output)[:500] if result.output else None
    })

    return {"status": "recorded", "task_id": result.task_id}


@app.post("/api/task/submit_sync", dependencies=[Depends(verify_api_key)])
async def submit_task_sync(task: TaskRequest, timeout: int = 180):
    """
    Synchronous task submission — blocks until an agent completes the task
    or the timeout expires. Designed for real-time clients like the Discord
    DnD bot that need a response within a single HTTP request lifecycle.

    The flow is:
        1. Route the task to the best available agent via weighted scoring
        2. Poll the task_results store every 1 second until the agent reports back
        3. Return the completed result directly, or a timeout error

    Connected to:
        - Discord bot's llm_service.py (submits chat inference requests)
        - router.py record_task_event() (populates task_results on completion)
    """
    import asyncio

    # Cap the timeout to a reasonable maximum of 5 minutes
    timeout = min(timeout, 300)

    # Step 1: Route the task using the standard weighted scoring system
    best_agent_id = route_task(task, timeout_seconds=settings.agent_timeout_seconds)

    if not best_agent_id:
        return {
            "status": "failed",
            "task_id": task.task_id,
            "error": "No suitable GPU agent is online. Please ensure at least one TaskMaster agent with a GPU is connected."
        }

    record_task_event(task.task_id, best_agent_id, "routed", f"Sync task assigned to {best_agent_id}")

    # Broadcast the routing event to any connected dashboards
    await dashboard_manager.broadcast_json({
        "type": "task_event",
        "task_id": task.task_id,
        "agent_id": best_agent_id,
        "status": "routed"
    })

    # Step 2: Poll for the result until timeout
    elapsed_seconds = 0
    while elapsed_seconds < timeout:
        result = get_task_result(task.task_id)
        if result:
            return {
                "status": result["status"],
                "task_id": task.task_id,
                "agent_id": result["agent_id"],
                "output": result["output"],
                "error": result.get("error")
            }
        await asyncio.sleep(1)
        elapsed_seconds += 1

    # Step 3: Timeout reached — return an error
    return {
        "status": "failed",
        "task_id": task.task_id,
        "error": f"Task timed out after {timeout} seconds. The GPU agent may be overloaded."
    }


@app.get("/api/task/history", dependencies=[Depends(verify_api_key)])
def get_task_history():
    """Returns the last 200 task events for the dashboard log."""
    return {"history": task_history}


@app.get("/api/task/poll", dependencies=[Depends(verify_api_key)])
async def poll_task(agent_id: str):
    """
    Agents call this endpoint on each heartbeat cycle to check if
    they have any assigned work waiting. Returns the next task in
    their queue, or an empty response if no work is pending.
    """
    task_data = poll_assigned_task(agent_id)

    if task_data:
        # Update the task status to running and broadcast to dashboards
        record_task_event(task_data["task_id"], agent_id, "running", "Agent picked up task")

        await dashboard_manager.broadcast_json({
            "type": "task_event",
            "task_id": task_data["task_id"],
            "agent_id": agent_id,
            "status": "running"
        })

        return {"task": task_data}

    return {"task": None}


# ═══════════════════════════════════════════════════════════════
# Configuration Sync Endpoint (API key required)
# ═══════════════════════════════════════════════════════════════

@app.post("/api/config/sync", dependencies=[Depends(verify_api_key)])
def sync_config(agent_id: str):
    """
    Agent polls this endpoint on startup and periodically to get its
    assigned Ollama configuration — which models to preload, concurrency
    limits, and any special parameters.
    """
    # Default config — in a full implementation this would read from a
    # database or YAML files in a configs/ directory keyed by agent_id
    config = AgentConfig(
        models_to_preload=["llama3", "mistral"],
        max_concurrent_models=2,
        skills=["basic_chat", "summarize", "translate"],
        ollama_options={
            "num_ctx": 4096,
            "temperature": 0.7
        }
    )
    return config


# ═══════════════════════════════════════════════════════════════
# Agent Log Upload Endpoint (API key required)
# ═══════════════════════════════════════════════════════════════

@app.post("/api/agent/logs", dependencies=[Depends(verify_api_key)])
async def receive_agent_logs(request: Request):
    """
    Agents push their log files here for centralized collection.
    Saves logs to agent_logs/{agent_id}/{timestamp}.log on the server.
    """
    import os
    from datetime import datetime, timezone

    body = await request.json()
    agent_id = body.get("agent_id", "unknown")
    log_content = body.get("log_content", "")

    if not log_content:
        raise HTTPException(status_code=400, detail="No log content provided")

    # Create the agent's log directory
    log_dir = os.path.join(os.path.dirname(__file__), "agent_logs", agent_id)
    os.makedirs(log_dir, exist_ok=True)

    # Save with timestamp filename
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    log_file = os.path.join(log_dir, f"{timestamp}.log")

    with open(log_file, "w", encoding="utf-8") as f:
        f.write(log_content)

    size_bytes = len(log_content.encode("utf-8"))
    logger.info(f"Received {size_bytes} bytes of logs from agent '{agent_id}' → {log_file}")

    return {"status": "ok", "bytes_received": size_bytes, "file": f"{agent_id}/{timestamp}.log"}


# ═══════════════════════════════════════════════════════════════
# WebSocket Endpoint for Dashboard
# ═══════════════════════════════════════════════════════════════

@app.websocket("/ws/dashboard")
async def websocket_dashboard(websocket: WebSocket):
    """
    Real-time WebSocket connection for dashboard clients.
    On connect, sends the current agent state immediately,
    then streams updates as heartbeats arrive.
    """
    # Validate API key from query parameter
    api_key = websocket.query_params.get("key", "")
    if api_key != settings.api_key:
        await websocket.accept()
        await websocket.close(code=4001, reason="Invalid API key")
        return

    await dashboard_manager.connect(websocket)

    try:
        # Send initial state snapshot on connect
        agents = get_active_agents(timeout_seconds=settings.agent_timeout_seconds)
        agents_serialized = {
            agent_id: agent_data.model_dump(mode="json")
            for agent_id, agent_data in agents.items()
        }
        status = get_system_status(timeout_seconds=settings.agent_timeout_seconds)

        await websocket.send_json({
            "type": "initial_state",
            "agents": agents_serialized,
            "system_status": status.model_dump(mode="json"),
            "task_history": task_history[-50:]  # Last 50 events
        })

        logger.info("Initial state sent to dashboard client")

        # Keep the connection alive — listen for any client messages
        while True:
            data = await websocket.receive_text()
            # Client can send ping or commands; for now we just keep alive
            if data == "ping":
                await websocket.send_json({"type": "pong"})

    except WebSocketDisconnect:
        dashboard_manager.disconnect(websocket)
        logger.info("Dashboard client disconnected normally")
    except Exception as e:
        logger.error(f"WebSocket error: {type(e).__name__}: {e}")
        dashboard_manager.disconnect(websocket)


# ═══════════════════════════════════════════════════════════════
# Application Entry Point
# ═══════════════════════════════════════════════════════════════

if __name__ == "__main__":
    logger.info(f"Starting TaskMaster C2 API on {settings.host}:{settings.port}")
    uvicorn.run(
        "main:app",
        host=settings.host,
        port=settings.port,
        reload=True
    )
