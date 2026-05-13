"""
config.py — Centralized Configuration for TaskMaster Backend
Loads all secrets and settings from environment variables or a .env file.
Used by main.py, router.py, and websocket_manager.py.
"""

import os
from pydantic_settings import BaseSettings
from typing import List


class Settings(BaseSettings):
    """
    Application settings loaded from environment variables.
    A .env file in the backend directory will be read automatically.
    """

    # ── Server Binding ──────────────────────────────────────────────
    host: str = "0.0.0.0"
    port: int = 8000

    # ── Authentication ──────────────────────────────────────────────
    # API key required in the X-API-Key header for all agent and task endpoints
    api_key: str = "changeme-taskmaster-secret"

    # ── CORS Origins ────────────────────────────────────────────────
    # Comma-separated list of allowed origins for the web dashboard
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # ── Agent Timeouts ──────────────────────────────────────────────
    # How many seconds before an agent is considered offline (no heartbeat)
    agent_timeout_seconds: int = 30

    # ── Cloudflare Tunnel (optional) ────────────────────────────────
    cloudflare_tunnel_token: str = ""

    # ── Certificate Paths ───────────────────────────────────────────
    certs_dir: str = os.path.join(os.path.dirname(__file__), "certs")

    @property
    def cors_origins_list(self) -> List[str]:
        """Parse the comma-separated CORS origins string into a list."""
        return [origin.strip() for origin in self.cors_origins.split(",")]

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


# Singleton instance used throughout the application
settings = Settings()
