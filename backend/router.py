"""
router.py — Agent Registry & Task Routing Engine
Manages the in-memory registry of active agents, scores them for
task assignment using weighted hardware metrics, and maintains
a task queue for pending work.
"""

import logging
from typing import Dict, Any, Optional, List
from datetime import datetime, timezone
from collections import deque
from models import AgentReport, TaskRequest, TaskStatus, SystemStatus

logger = logging.getLogger("taskmaster.router")

# ═══════════════════════════════════════════════════════════════
# In-Memory Stores
# In production, these could be backed by Redis or a database.
# ═══════════════════════════════════════════════════════════════

# Registry of all agents that have sent at least one heartbeat
active_agents: Dict[str, AgentReport] = {}

# Queue of tasks waiting to be routed (no suitable agent was available)
pending_task_queue: deque = deque(maxlen=100)

# Tasks assigned to specific agents, waiting for them to poll
# Key: agent_id, Value: list of TaskRequest dicts ready for pickup
assigned_tasks: Dict[str, list] = {}

# History of completed/failed tasks for the dashboard log
task_history: List[Dict[str, Any]] = []

# Completed task results keyed by task_id for synchronous retrieval.
# When external clients (like the Discord DnD bot) submit tasks via
# /api/task/submit_sync, they block waiting for the result. This dict
# is populated by record_task_event when an agent reports completion.
# Entries are ephemeral — consumed on read and auto-expire.
task_results: Dict[str, Dict[str, Any]] = {}


# ═══════════════════════════════════════════════════════════════
# Agent Registry Operations
# ═══════════════════════════════════════════════════════════════

def update_agent_status(report: AgentReport):
    """
    Called on every heartbeat. Updates the agent's entry in the registry
    with fresh hardware metrics and a current timestamp.
    Also checks the pending queue for tasks that can now be routed
    to this agent.
    """
    report.timestamp = datetime.now(timezone.utc)
    active_agents[report.agent_id] = report
    logger.debug(f"Heartbeat from {report.agent_id} — CPU: {report.hardware.cpu_percent}%")

    # Drain any pending tasks that this agent can now handle
    drain_pending_queue_for_agent(report)


def get_active_agents(timeout_seconds: int = 30) -> Dict[str, AgentReport]:
    """
    Returns only agents whose last heartbeat was within the timeout window.
    Dead agents are filtered out but not removed from the registry
    (they may come back online).
    """
    now = datetime.now(timezone.utc)
    alive_agents = {
        agent_id: agent_data
        for agent_id, agent_data in active_agents.items()
        if agent_data.timestamp and (now - agent_data.timestamp).total_seconds() < timeout_seconds
    }
    return alive_agents


def get_all_agents() -> Dict[str, AgentReport]:
    """Returns all agents including offline ones (for the dashboard)."""
    return active_agents


def remove_agent(agent_id: str):
    """Manually remove an agent from the registry."""
    if agent_id in active_agents:
        del active_agents[agent_id]
        logger.info(f"Agent {agent_id} removed from registry")


# ═══════════════════════════════════════════════════════════════
# Weighted Agent Scoring
# ═══════════════════════════════════════════════════════════════

def calculate_agent_score(agent: AgentReport, task: TaskRequest) -> float:
    """
    Scores an agent's suitability for a task using weighted metrics.
    Higher score = better fit. Returns -1 if the agent is disqualified.
    
    Scoring weights:
      - Free RAM:      40%  (more headroom for model loading)
      - CPU headroom:  25%  (lower usage = more available compute)
      - GPU VRAM:      25%  (only if task requires GPU)
      - Model cache:   10%  (agent already has the preferred model loaded)
    """
    hardware = agent.hardware

    # ── Hard Disqualifications ──────────────────────────────────
    # Agent must have all required skills
    if not all(skill in agent.skills for skill in task.required_skills):
        return -1

    # Agent must have a GPU if the task requires one
    if task.requires_gpu and not hardware.gpu_available:
        return -1

    # ── Soft Scoring ────────────────────────────────────────────
    score = 0.0

    # Free RAM score (0-100 scale, normalized against 32GB reference)
    ram_free_mb = hardware.ram_total_mb - hardware.ram_used_mb
    ram_score = min((ram_free_mb / 32768) * 100, 100)
    score += ram_score * 0.40

    # CPU headroom score (100 minus current usage)
    cpu_headroom = 100.0 - hardware.cpu_percent
    score += cpu_headroom * 0.25

    # GPU VRAM score (only if GPU is present and task wants it)
    if hardware.gpu_available and hardware.gpu_details:
        # Sum free VRAM across all GPUs on this agent
        total_vram_free = sum(
            gpu.get("memoryFree", 0)
            for gpu in hardware.gpu_details
        )
        vram_score = min((total_vram_free / 24000) * 100, 100)  # Normalize against 24GB reference
        score += vram_score * 0.25
    elif not task.requires_gpu:
        # No GPU needed and none present — neutral, give partial score
        score += 50 * 0.25

    # Model cache bonus — agent already has the requested model loaded
    if task.preferred_model and task.preferred_model in agent.models:
        score += 100 * 0.10

    return round(score, 2)


def route_task(task: TaskRequest, timeout_seconds: int = 30) -> Optional[str]:
    """
    Finds the best agent for a given task using weighted scoring.
    Returns agent_id if found, else None (task gets queued).
    When an agent is selected, the task is placed in their assigned_tasks
    list so they can pick it up on their next poll.
    """
    agents = get_active_agents(timeout_seconds)

    best_agent_id = None
    best_score = -1

    for agent_id, agent_info in agents.items():
        score = calculate_agent_score(agent_info, task)

        if score > best_score:
            best_score = score
            best_agent_id = agent_id

    if best_agent_id:
        logger.info(f"Task {task.task_id} routed to {best_agent_id} (score: {best_score})")
        # Place the task in the agent's pickup queue
        assign_task_to_agent(best_agent_id, task)
    else:
        logger.warning(f"No suitable agent for task {task.task_id} — adding to queue")
        pending_task_queue.append(task)

    return best_agent_id


def assign_task_to_agent(agent_id: str, task: TaskRequest):
    """
    Place a task into an agent's assigned queue so they can
    retrieve it on their next poll cycle.
    """
    if agent_id not in assigned_tasks:
        assigned_tasks[agent_id] = []

    assigned_tasks[agent_id].append(task.model_dump())
    logger.info(f"Task {task.task_id} queued for pickup by {agent_id}")


def poll_assigned_task(agent_id: str) -> Optional[dict]:
    """
    Returns the next task assigned to an agent, or None if
    the agent has no pending work. Tasks are served first-in-first-out.
    """
    if agent_id in assigned_tasks and assigned_tasks[agent_id]:
        task_data = assigned_tasks[agent_id].pop(0)
        logger.info(f"Agent {agent_id} picked up task {task_data['task_id']}")
        return task_data
    return None


def drain_pending_queue_for_agent(agent: AgentReport):
    """
    When a new heartbeat arrives, check if any pending tasks in the
    queue can now be routed to this agent. Moves matching tasks
    from the pending queue into the agent's assigned queue.
    """
    if not pending_task_queue:
        return

    # Iterate through a copy and remove tasks that match
    remaining_tasks = deque(maxlen=100)

    while pending_task_queue:
        task = pending_task_queue.popleft()
        score = calculate_agent_score(agent, task)

        if score > 0:
            # This agent can handle the task — assign it
            assign_task_to_agent(agent.agent_id, task)
            record_task_event(task.task_id, agent.agent_id, "routed",
                              f"Assigned to {agent.agent_id} (from pending queue)")
            logger.info(f"Pending task {task.task_id} drained to {agent.agent_id}")
        else:
            # Task still can't be handled — keep in queue
            remaining_tasks.append(task)

    # Put unmatched tasks back
    pending_task_queue.extend(remaining_tasks)


# ═══════════════════════════════════════════════════════════════
# Task History
# ═══════════════════════════════════════════════════════════════

def record_task_event(task_id: str, agent_id: str, status: str, detail: str = "", output: Any = None):
    """Append a task event to the history log (visible on dashboard).
    
    When a task completes or fails, the output is also stored in the
    task_results dict so synchronous clients can retrieve it.
    
    Connected to:
        - submit_task_sync() in main.py (polls task_results for the response)
        - report_task_result() in main.py (agent reports completion)
    """
    task_history.append({
        "task_id": task_id,
        "agent_id": agent_id,
        "status": status,
        "detail": detail,
        "timestamp": datetime.now(timezone.utc).isoformat()
    })
    # Keep only the last 200 events to prevent unbounded growth
    while len(task_history) > 200:
        task_history.pop(0)

    # Store the result for synchronous retrieval if this is a terminal state
    if status in ("completed", "failed"):
        task_results[task_id] = {
            "status": status,
            "output": output,
            "error": detail if status == "failed" else None,
            "agent_id": agent_id,
            "timestamp": datetime.now(timezone.utc).isoformat()
        }


def get_task_result(task_id: str) -> Optional[Dict[str, Any]]:
    """Retrieve and consume a completed task result for synchronous clients.
    Returns None if no result is available yet.
    """
    return task_results.pop(task_id, None)


def get_system_status(timeout_seconds: int = 30) -> SystemStatus:
    """Aggregate cluster-level metrics for the dashboard header."""
    online = get_active_agents(timeout_seconds)

    total_ram = sum(a.hardware.ram_total_mb for a in online.values())
    used_ram = sum(a.hardware.ram_used_mb for a in online.values())
    gpu_count = sum(
        len(a.hardware.gpu_details)
        for a in online.values()
        if a.hardware.gpu_available
    )

    return SystemStatus(
        total_agents=len(active_agents),
        online_agents=len(online),
        total_ram_mb=round(total_ram, 2),
        used_ram_mb=round(used_ram, 2),
        total_gpu_count=gpu_count,
        pending_tasks=len(pending_task_queue),
        completed_tasks=sum(1 for t in task_history if t["status"] == "completed")
    )
