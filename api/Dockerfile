# Port of Spain Notes — API image
# Dependencies are installed with uv (fast, reproducible) into a virtualenv.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    VIRTUAL_ENV=/app/.venv \
    PATH="/app/.venv/bin:$PATH"

# uv for fast, reproducible installs (pinned).
COPY --from=ghcr.io/astral-sh/uv:0.11.17 /uv /usr/local/bin/uv

WORKDIR /app

# Install dependencies first for better layer caching.
COPY requirements.txt .
RUN uv venv /app/.venv && uv pip install --no-cache -r requirements.txt

# Copy the application (top-level modules + packages).
COPY main.py config.py database.py errors.py ./
COPY models/ ./models/
COPY schemas/ ./schemas/
COPY services/ ./services/
COPY routes/ ./routes/
COPY db/ ./db/

# Run as a non-root user.
RUN useradd -m appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# Healthcheck so orchestrators/compose can verify liveness.
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=5 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2).status==200 else 1)"

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
