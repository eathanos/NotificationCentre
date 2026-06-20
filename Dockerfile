# ─────────────────────────────────────────────────────────────────────────────
# Notification Centre & AI Gateway
#
# Builds an image for the Core process (FastAPI HTTP API + Telegram bot polling).
# The MCP server shares the same image — override the command to run it:
#   docker run ... <image> python run_mcp.py
# ─────────────────────────────────────────────────────────────────────────────

# ── Builder: install dependencies into a venv ────────────────────────────────
FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Create an isolated venv we can copy wholesale into the runtime stage.
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Install deps from pyproject first for better layer caching. We copy the
# package source too because the project is a PEP 621 package (pip needs it to
# resolve `[project]`), but a code-only change still reuses the wheel cache.
COPY pyproject.toml README.md ./
COPY app ./app
COPY mcp_server ./mcp_server
RUN pip install .

# ── Runtime: minimal image with just the venv + source ───────────────────────
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    CORE_HOST=0.0.0.0 \
    CORE_PORT=8000

WORKDIR /app

# Run as a non-root user.
RUN useradd --create-home --uid 10001 appuser

COPY --from=builder /opt/venv /opt/venv
COPY app ./app
COPY mcp_server ./mcp_server
COPY run_core.py run_mcp.py ./

# SQLite DB / writable state lives here by default (DATABASE_URL=sqlite+...:///./...).
RUN mkdir -p /app/data && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# Config is supplied at runtime via --env-file .env (see .env.example).
CMD ["python", "run_core.py"]
