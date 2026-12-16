# Kompanion — backend + web UI image.
#
# This image runs only the FastAPI backend and the web UI served at
# http://localhost:8000. The voice listener, HUD, hotkey and the
# desktop-integration capabilities (audio, brightness, windows, clipboard,
# screen) are intentionally NOT part of this image — they require the host
# Wayland/KDE session and do not work inside a container.
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    NOTES_DIR=/app/data/notes

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*

# Install Python deps first for better layer caching
COPY requirements-docker.txt ./
RUN pip install --no-cache-dir -r requirements-docker.txt

# Application code
COPY backend ./backend
COPY static ./static
COPY config ./config

# Runtime data (memory.db + notes) lives under /app/data — mount a volume here
RUN mkdir -p /app/data/notes

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/ >/dev/null || exit 1

# Bind to 0.0.0.0 so the port is reachable from outside the container
CMD ["python3", "backend/main.py", "--host", "0.0.0.0", "--port", "8000"]
