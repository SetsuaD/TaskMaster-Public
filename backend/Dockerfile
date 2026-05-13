# ══════════════════════════════════════════════════════════════
# TaskMaster API Backend — Production Dockerfile
# Uses python:3.11-slim with curl for Docker healthcheck.
# ══════════════════════════════════════════════════════════════

FROM python:3.11-slim

# Install curl for the Docker healthcheck probe
RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies first (leverages Docker layer caching)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Create persistent directories (will be mounted as bind-mounts in production)
RUN mkdir -p /app/certs /app/agent_logs

# Expose the API port (nginx proxies to this)
EXPOSE 8000

# Health check — Docker and compose use this to verify the container is ready
HEALTHCHECK --interval=15s --timeout=5s --retries=3 --start-period=10s \
    CMD curl -f http://localhost:8000/api/status || exit 1

# Start the FastAPI server with Uvicorn
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
