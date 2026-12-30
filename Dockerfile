# syntax=docker/dockerfile:1.7

# -----------------------------------------------------------------------------
# Stage 1: Dependency builder
# Uses a virtual environment so the runtime image stays minimal and clean.
# -----------------------------------------------------------------------------
FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /build

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY backend/requirements.txt ./requirements.txt
RUN pip install --upgrade pip && \
    pip install -r requirements.txt

# -----------------------------------------------------------------------------
# Stage 2: Production runtime
# Matches app/main.py path layout:
#   ROOT = /app          -> serves /app/frontend and writes /app/artifacts
#   CWD  = /app/backend  -> imports app.main:app and stores ./data/topic14.db
# -----------------------------------------------------------------------------
FROM python:3.12-slim AS runtime

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATABASE_URL="sqlite:///./data/topic14.db" \
    ARTIFACT_DIR="artifacts" \
    MAX_HOPS="5" \
    CALL_TIMEOUT_SECONDS="20" \
    MAX_INPUT_TOKENS="120000" \
    ANTHROPIC_MODEL="claude-sonnet-4-20250514" \
    OPENAI_MODEL="gpt-4.1-mini"

LABEL org.opencontainers.image.title="Topic 14 Assessment Lab" \
      org.opencontainers.image.description="FastAPI + static web workbench for Claude/OpenAI assessment tasks" \
      org.opencontainers.image.version="1.0.0"

# Create dedicated non-root user and group
RUN groupadd --gid 10001 appgroup && \
    useradd --uid 10001 --gid appgroup --no-create-home --home-dir /app --shell /sbin/nologin appuser

WORKDIR /app

# Copy pre-built virtual environment from builder stage
COPY --from=builder /opt/venv /opt/venv

# Copy application source (backend + static frontend)
COPY --chown=appuser:appgroup backend/ ./backend/
COPY --chown=appuser:appgroup frontend/ ./frontend/

# Ensure runtime writable directories exist for SQLite DB and JSON artifacts
RUN mkdir -p /app/backend/data /app/artifacts && \
    chown -R appuser:appgroup /app/backend/data /app/artifacts

WORKDIR /app/backend

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request, sys; r = urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3); sys.exit(0 if r.status == 200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
