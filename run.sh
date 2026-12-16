#!/bin/bash
# Local Assistant Launcher

# Exit on unset variables, but not on every error (pip warnings would abort the script)
set -u

# Change to the script's directory
cd "$(dirname "$0")"

echo "==========================================="
echo "   Starting Local Assistant...             "
echo "==========================================="

# Python version the venv is built on. Pinned because onnxruntime (wake word) often
# has no wheel for the newest Python yet; a Fedora upgrade switching /usr/bin/python3
# would otherwise break the venv. Install with: sudo dnf install python3.14
PYTHON_BIN="${KOMPANION_PYTHON:-python3.14}"
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
    echo "[!] $PYTHON_BIN not found. Install it: sudo dnf install $PYTHON_BIN"
    echo "    (or set KOMPANION_PYTHON to another interpreter)"
    exit 1
fi

# Create virtual environment if it doesn't exist
if [ ! -d "venv" ]; then
    echo "[*] Creating Python virtual environment (venv) with $PYTHON_BIN..."
    "$PYTHON_BIN" -m venv venv
elif ! venv/bin/python3 -c "" >/dev/null 2>&1; then
    echo "[!] venv interpreter is broken (Python upgrade?). Repointing to $PYTHON_BIN..."
    ln -sfn "$(command -v "$PYTHON_BIN")" venv/bin/python3
fi

# Activate virtual environment
echo "[*] Activating virtual environment..."
source venv/bin/activate

# Install/update dependencies only when requirements changed
REQ_HASH_FILE="venv/.requirements.sha256"
REQ_HASH="$(sha256sum requirements.lock | awk '{print $1}')"
OLD_REQ_HASH=""
if [ -f "$REQ_HASH_FILE" ]; then
    OLD_REQ_HASH="$(cat "$REQ_HASH_FILE")"
fi

if [ "$REQ_HASH" != "$OLD_REQ_HASH" ]; then
    echo "[*] Installing/updating Python dependencies..."
    pip install --upgrade pip -q
    # openwakeword needs --no-deps: tflite-runtime is unavailable on Python 3.13+
    # We use the ONNX backend (onnxruntime) which is installed via requirements.lock
    pip install openwakeword==0.6.0 --no-deps --no-warn-conflicts -q
    # Exact, tested versions — an upstream release can't break a fresh start
    pip install -r requirements.lock --no-warn-conflicts -q
    printf "%s\n" "$REQ_HASH" > "$REQ_HASH_FILE"
else
    echo "[*] Python dependencies unchanged."
fi

# Stop a process; a model server that is busy or hung can ignore SIGTERM, so escalate
# to SIGKILL after ~3 s (otherwise it keeps holding GPU memory).
stop_pid() {
    local pid="$1"
    kill "$pid" 2>/dev/null || return 0
    for _ in 1 2 3 4 5 6; do
        kill -0 "$pid" 2>/dev/null || return 0
        sleep 0.5
    done
    echo "[!] PID $pid ignored SIGTERM, forcing stop."
    kill -9 "$pid" 2>/dev/null || true
}

# Stop leftover instances of a model server binary that are NOT serving the port
# (orphans from a crashed/killed launcher hold VRAM for nothing). The one serving the
# port is kept and reused below.
stop_stale_servers() {
    local bin="$1" port="$2" serving pid
    serving=$(lsof -t -iTCP:"$port" -sTCP:LISTEN 2>/dev/null | head -1)
    for pid in $(pgrep -u "$(id -u)" -f -- "^$bin( |\$)" 2>/dev/null); do
        [ "$pid" = "$serving" ] && continue
        echo "[*] Stopping orphaned $(basename "$bin") (PID $pid, not serving port $port)..."
        stop_pid "$pid"
    done
}

# Set trap to clean up the backend process when this script is closed/terminated
CLEANED_UP=0
cleanup() {
    [ "$CLEANED_UP" = "1" ] && exit
    CLEANED_UP=1
    echo ""
    echo "[*] Stopping background processes..."
    if [ ! -z "${SERVER_PID:-}" ]; then
        kill "$SERVER_PID" 2>/dev/null || true
    fi
    if [ ! -z "${LISTENER_PID:-}" ]; then
        kill "$LISTENER_PID" 2>/dev/null || true
    fi
    if [ ! -z "${REMINDER_PID:-}" ]; then
        kill "$REMINDER_PID" 2>/dev/null || true
    fi
    if [ ! -z "${LLAMA_PID:-}" ]; then
        stop_pid "$LLAMA_PID"
    fi
    if [ ! -z "${WHISPER_PID:-}" ]; then
        stop_pid "$WHISPER_PID"
    fi
    # Model servers restarted by the backend after Gaming mode run in their own session and
    # are unknown to this script; the backend recorded them (pid + start time) -> stop exactly those.
    PYTHONPATH=backend python3 -c "from capabilities.gaming.executor import stop_launched; n = stop_launched(); print(f'[*] Stopped {n} model server(s) restarted by Gaming mode.') if n else None" 2>/dev/null || true
    echo "[*] Assistant stopped successfully."
    exit
}
# SIGHUP = terminal window closed: clean up as well, otherwise the model servers keep running.
trap cleanup SIGINT SIGTERM SIGHUP

# Kill any leftover processes before starting fresh.
pkill -f "python3 backend/main.py" 2>/dev/null || true
pkill -f "python3 scripts/listener.py" 2>/dev/null || true
pkill -f "python3 scripts/reminder_daemon.py" 2>/dev/null || true
sleep 0.5

# Also free port 8000 if still occupied
if which lsof >/dev/null 2>&1; then
    OLD_PID=$(lsof -t -i:8000 2>/dev/null)
    if [ -n "$OLD_PID" ]; then
        echo "[*] Port 8000 is still occupied (PID $OLD_PID). Stopping it..."
        kill "$OLD_PID" 2>/dev/null || true
        sleep 0.5
    fi
fi

# Load .env for local AI server detection
if [ -f .env ]; then
    set -a; source .env; set +a
fi

# Keep local models off across launcher restarts while Gaming mode is enabled.
GAMING_MODE=$(python3 - <<'GAMING_PY'
import json
from pathlib import Path
try:
    state = json.loads(Path("data/gaming-mode.json").read_text())
    print("1" if state.get("enabled") else "0")
except (OSError, ValueError, AttributeError):
    print("0")
GAMING_PY
)
if [ "$GAMING_MODE" = "1" ]; then
    echo "[*] Gaming mode active: local model servers stay off."
fi

# Start llama-server if LLM_BASE_URL points to localhost and binary exists
LLAMA_PID=""
if [ "$GAMING_MODE" != "1" ] && echo "${LLM_BASE_URL:-}" | grep -qE "127\.0\.0\.1|localhost"; then
    LLAMA_BIN="${LLAMA_SERVER:-$HOME/llama.cpp/build/bin/llama-server}"
    LLAMA_MDL="${LLAMA_MODEL:-$HOME/llama.cpp/models/Qwen2.5-7B-Instruct-Q4_K_M.gguf}"
    LLAMA_PORT=$(echo "${LLM_BASE_URL:-8080}" | grep -oP ':\K\d+' | head -1)
    LLAMA_PORT="${LLAMA_PORT:-8080}"
    if [ -f "$LLAMA_BIN" ] && [ -f "$LLAMA_MDL" ]; then
        stop_stale_servers "$LLAMA_BIN" "$LLAMA_PORT"
        if ! lsof -i:"$LLAMA_PORT" >/dev/null 2>&1; then
            echo "[*] Starting llama-server on port $LLAMA_PORT..."
            "$LLAMA_BIN" -m "$LLAMA_MDL" --port "$LLAMA_PORT" --host 127.0.0.1 \
                -ngl "${LLAMA_GPU_LAYERS:-99}" -c "${LLAMA_CTX:-8192}" --parallel 1 \
                > /tmp/llama-server.log 2>&1 &
            LLAMA_PID=$!
            sleep 3
        else
            echo "[*] llama-server is already running on port $LLAMA_PORT."
            echo "    If you changed LLAMA_CTX, stop the existing llama-server before restarting Kompanion."
        fi
    fi
fi

# Start whisper-server if WHISPER_BASE_URL points to localhost and binary exists
WHISPER_PID=""
if [ "$GAMING_MODE" != "1" ] && echo "${WHISPER_BASE_URL:-}" | grep -qE "127\.0\.0\.1|localhost"; then
    WHISPER_BIN="${WHISPER_SERVER:-$HOME/whisper.cpp/build/bin/whisper-server}"
    WHISPER_MDL="${WHISPER_MODEL:-$HOME/whisper.cpp/models/ggml-large-v3-turbo.bin}"
    WHISPER_PORT=$(echo "${WHISPER_BASE_URL:-8081}" | grep -oP ':\K\d+' | head -1)
    WHISPER_PORT="${WHISPER_PORT:-8081}"
    WHISPER_LANG="${WHISPER_LANGUAGE:-en}"
    if [ -f "$WHISPER_BIN" ] && [ -f "$WHISPER_MDL" ]; then
        stop_stale_servers "$WHISPER_BIN" "$WHISPER_PORT"
        if ! lsof -i:"$WHISPER_PORT" >/dev/null 2>&1; then
            echo "[*] Starting whisper-server on port $WHISPER_PORT..."
            "$WHISPER_BIN" -m "$WHISPER_MDL" -l "$WHISPER_LANG" \
                --host 127.0.0.1 --port "$WHISPER_PORT" \
                > /tmp/whisper-server.log 2>&1 &
            WHISPER_PID=$!
            sleep 2
        else
            echo "[*] whisper-server is already running on port $WHISPER_PORT."
        fi
    fi
fi

# Start FastAPI server in the background
echo "[*] Starting FastAPI backend at http://127.0.0.1:8000..."
python3 backend/main.py &
SERVER_PID=$!

# Start speech hotkey overlay listener in the background
echo "[*] Starting Kompanion voice overlay in the background..."
# Pass --wakeword flag if WAKE_WORD_ENABLED=1 is set in .env
WAKEWORD_FLAG=""
if grep -qE "^WAKE_WORD_ENABLED=1" .env 2>/dev/null; then
    WAKEWORD_FLAG="--wakeword"
    echo "[*] Wake-word mode enabled (WAKE_WORD_ENABLED=1 in .env)"
fi
python3 scripts/listener.py $WAKEWORD_FLAG &
LISTENER_PID=$!

# Start reminder daemon in the background
echo "[*] Starting reminder daemon..."
python3 scripts/reminder_daemon.py &
REMINDER_PID=$!

# Wait a moment for uvicorn to boot up
sleep 1.5

echo "==========================================="
echo " Assistant is running. Press [Ctrl+C] to stop."
echo "==========================================="

# Wait for the background backend process; if it ends on its own, stop the rest too.
wait "$SERVER_PID"
cleanup
