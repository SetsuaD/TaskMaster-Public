"""
websocket_manager.py — Real-Time WebSocket Connection Manager
Manages WebSocket connections from the frontend dashboard.
When an agent heartbeat arrives, the backend broadcasts the updated
agent registry to all connected dashboard clients in real time.
"""

import json
import logging
from typing import List
from fastapi import WebSocket

logger = logging.getLogger("taskmaster.websocket")


class ConnectionManager:
    """
    Tracks active WebSocket connections from dashboard clients.
    Provides broadcast capability so heartbeat updates reach
    every connected browser tab instantly.
    """

    def __init__(self):
        # List of all currently connected dashboard WebSocket clients
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        """Accept a new WebSocket connection and add it to the pool."""
        await websocket.accept()
        self.active_connections.append(websocket)
        logger.info(f"Dashboard client connected. Total connections: {len(self.active_connections)}")

    def disconnect(self, websocket: WebSocket):
        """Remove a disconnected client from the pool."""
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
        logger.info(f"Dashboard client disconnected. Total connections: {len(self.active_connections)}")

    async def broadcast_json(self, data: dict):
        """
        Send a JSON message to every connected dashboard client.
        Automatically cleans up any connections that have gone stale.
        """
        stale_connections = []

        for connection in self.active_connections:
            try:
                await connection.send_json(data)
            except Exception:
                # Connection died — mark for removal
                stale_connections.append(connection)

        # Clean up dead connections after iteration
        for stale in stale_connections:
            self.disconnect(stale)


# Singleton instance shared across the application
dashboard_manager = ConnectionManager()
