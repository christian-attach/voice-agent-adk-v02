# ────────────────────────────────────────────────────────────────
# Stage 1 — Build dependencies
# ────────────────────────────────────────────────────────────────
FROM python:3.12-slim AS builder

# System-level build tools only — not carried into final image
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build

# Copy only dependency manifest first (layer-caching optimisation)
COPY requirements.txt .

# Install into an isolated prefix we can copy wholesale into the final stage
RUN pip install --upgrade pip \
    && pip install --prefix=/install --no-cache-dir -r requirements.txt


# ────────────────────────────────────────────────────────────────
# Stage 2 — Runtime image
# ────────────────────────────────────────────────────────────────
FROM python:3.12-slim AS runtime

# Non-root user for least-privilege execution
RUN useradd --uid 10001 --create-home --shell /bin/bash appuser

WORKDIR /app

# Copy installed packages from builder
COPY --from=builder /install /usr/local

# Copy application source
COPY backend/ ./backend/
COPY frontend/ ./frontend/

# Ensure Python finds the package
ENV PYTHONPATH=/app

# Runtime tuning
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8080

EXPOSE 8080

USER appuser

# Health check for Cloud Run / container orchestrators
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:${PORT}/health')"

CMD ["python", "-m", "uvicorn", "backend.main:app", \
     "--host", "0.0.0.0", \
     "--port", "8080", \
     "--log-level", "info", \
     "--ws-ping-interval", "20", \
     "--ws-ping-timeout", "10"]
