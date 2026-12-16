# Running Kompanion in Docker

The Docker image runs the **FastAPI backend and the web UI**. The dashboard is
available on the host at `http://localhost:8000`. The Compose example publishes
port 8000 on localhost only, because the API has no login and the Settings tab
manages credentials. To reach it from another device anyway, change the port
mapping to `8000:8000` **and** list the name you open it with in
`ASSISTANT_ALLOWED_HOSTS` (e.g. `ASSISTANT_ALLOWED_HOSTS=192.168.1.20`) and
`ASSISTANT_CORS_ORIGINS` (e.g. `http://192.168.1.20:8000`); otherwise the
backend answers 403. Anyone on that network can then control it.
It is meant for people who want to try Kompanion's command/web interface without
setting up a Python environment on their host.

## What works in the container

- The web UI (Dashboard, Notes, Logs and Settings)
- `POST /api/execute` for text commands
- Capabilities that don't touch the desktop: notes, tasks, timers/reminders,
  calendar, weather, browser search, file/LLM-based intents
- Command history, memory and embeddings (`data/memory.db`)

## What does **not** work in the container

These need the host's Wayland/KDE session and are not part of the image:

- Voice listener, wake word, push-to-talk hotkey, the HUD overlay (PyQt6)
- Desktop control: audio/volume, monitor brightness (ddcutil), window
  move/close (KWin), clipboard (wl-paste/wl-copy), screen capture (grim)

For the full desktop experience, run Kompanion natively with `./run.sh`.

## Quick start

```bash
cp .env.example .env          # then edit it (see below)
docker compose up --build
# open http://localhost:8000
```

Stop with `Ctrl+C`, or `docker compose down` to remove the container.

## Configuration

Kompanion reads `.env` at startup, and the **Settings** tab writes back to it.
The compose file mounts `./.env` into the container read-write so both keep working.

For an LLM-backed experience you typically want a reachable
OpenAI-compatible endpoint. A few notes for Docker:

- A cloud provider (OpenAI, Groq, Together, …) works as-is — just set
  `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY` in `.env`.
- A local LLM server (Ollama / llama.cpp) running on the **host** is reachable
  from the container via `host.docker.internal`, e.g.
  `LLM_BASE_URL=http://host.docker.internal:11434/v1`.
  On Linux, add this to the `kompanion` service in `docker-compose.yml`:

  ```yaml
      extra_hosts:
        - "host.docker.internal:host-gateway"
  ```

OAuth redirect URIs (Spotify/Calendar) point at `127.0.0.1:8000`; since the port
is published on the host this keeps working when you browse from the host machine.

## Data & volumes

- `kompanion-data` (named volume) → `/app/data`: `memory.db` and notes persist
  across restarts.
- `./config` is mounted so you can edit `apps.json`, `shortcuts.json` and
  `urls.json` live (no rebuild needed).

## Building the image only

```bash
docker build -t kompanion-backend .
docker run --rm -p 8000:8000 \
  -v "$PWD/.env:/app/.env" \
  -v kompanion-data:/app/data \
  kompanion-backend
```
