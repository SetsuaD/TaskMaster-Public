# ══════════════════════════════════════════════════════════════
# TaskMaster Frontend — Multi-Stage Production Dockerfile
#
# Stage 1: Build the React app with Node.js
# Stage 2: Serve the static files with nginx
#
# NOTE: This Dockerfile expects the build context to be the
# repo root (set in docker-compose.yml) so it can access
# both the frontend source and the nginx config.
# ══════════════════════════════════════════════════════════════

# ── Stage 1: Build ───────────────────────────────────────────
FROM node:22-alpine AS builder

WORKDIR /app

# Install dependencies first (leverages Docker layer caching)
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci --silent

# Copy source code and build the production bundle
COPY frontend/ .
RUN npm run build

# ── Stage 2: Serve with Nginx ────────────────────────────────
FROM nginx:alpine

# Copy the nginx configuration from the repo root context
COPY nginx/nginx.conf /etc/nginx/conf.d/default.conf

# Copy the built frontend from the builder stage
COPY --from=builder /app/dist /usr/share/nginx/html

# Expose port 80 for the reverse proxy
EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
