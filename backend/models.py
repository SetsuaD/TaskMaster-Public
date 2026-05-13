"""
models.py — Pydantic Data Models for TaskMaster C2
Defines all request/response schemas for agent communication,
task routing, configuration sync, and system status.
"""

from pydantic import BaseModel
from typing import Dict, Any, List, Optional
from datetime import datetime
from enum import Enum


# ═══════════════════════════════════════════════════════════════
# Agent Hardware & Status Models
# ═══════════════════════════════════════════════════════════════

class AgentHardware(BaseModel):
    """Hardware telemetry snapshot from an agent node."""
    cpu_percent: float
    ram_total_mb: float
    ram_used_mb: float
    disk_total_mb: float
    disk_free_mb: float
    gpu_available: bool
    gpu_details: List[Dict[str, Any]] = []


class AgentReport(BaseModel):
    """
    Heartbeat payload sent by agents every 5 seconds.
    Contains hardware metrics, installed models, skills, and
    a callback URL so the server can push tasks back to the agent.
    """
    agent_id: str
    os_info: str
    hardware: AgentHardware
    skills: List[str] = []
    models: List[str] = []
    callback_url: Optional[str] = None  # Agent's own API endpoint for receiving tasks
    ip_address: Optional[str] = None    # Auto-detected network address
    timestamp: Optional[datetime] = None


# ═══════════════════════════════════════════════════════════════
# Task Models
# ═══════════════════════════════════════════════════════════════

class TaskStatus(str, Enum):
    """Lifecycle states for a submitted task."""
    PENDING = "pending"
    ROUTED = "routed"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class TaskRequest(BaseModel):
    """
    Incoming task submission from an external client or the dashboard.
    The router picks the best agent based on required skills, GPU needs,
    and available resources.
    """
    task_id: str
    template: str           # Which skill template to use (e.g., "chat", "summarize")
    parameters: Dict[str, Any]
    required_skills: List[str] = []
    requires_gpu: bool = False
    preferred_model: Optional[str] = None  # Hint for which Ollama model to use


class TaskResponse(BaseModel):
    """Response after a task is routed to an agent."""
    task_id: str
    agent_id: str
    status: TaskStatus
    result: Any = None


class TaskResult(BaseModel):
    """
    Result payload sent back by an agent after completing a task.
    The agent POSTs this to the TaskMaster when work is done.
    """
    task_id: str
    agent_id: str
    status: TaskStatus
    output: Any = None
    error: Optional[str] = None
    execution_time_seconds: Optional[float] = None


# ═══════════════════════════════════════════════════════════════
# Configuration Sync Models
# ═══════════════════════════════════════════════════════════════

class AgentConfig(BaseModel):
    """
    Configuration payload pushed to agents during sync.
    Tells the agent which Ollama models to have ready and
    how many concurrent inference slots to maintain.
    """
    models_to_preload: List[str] = []
    max_concurrent_models: int = 2
    skills: List[str] = []
    ollama_options: Dict[str, Any] = {}  # Extra Ollama parameters (context size, temperature, etc.)


# ═══════════════════════════════════════════════════════════════
# System Status Models
# ═══════════════════════════════════════════════════════════════

class SystemStatus(BaseModel):
    """Aggregate cluster health for the dashboard header."""
    total_agents: int = 0
    online_agents: int = 0
    total_ram_mb: float = 0.0
    used_ram_mb: float = 0.0
    total_gpu_count: int = 0
    pending_tasks: int = 0
    completed_tasks: int = 0
