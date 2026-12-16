"""Runtime settings shared by all listener modules (.env, HUD look, hotkey)."""
import os

from evdev import ecodes

ASSISTANT_URL = "http://127.0.0.1:8000/api/execute"


HOTKEY = ecodes.KEY_RIGHTCTRL


HUD_STYLE = "kompanion"    # overridden by HUD_STYLE env var in main()


HUD_POSITION = "bottom-right"  # overridden by HUD_POSITION env var in main()


# scripts/voice/config.py -> project root
PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def load_env():
    env_path = os.path.join(PROJECT_DIR, ".env")
    if not os.path.exists(env_path):
        return
    with open(env_path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _env_int(name: str, default: int) -> int:
    try:
        return int(float(os.environ.get(name, default)))
    except (TypeError, ValueError):
        return default


def _env_float(name: str) -> float | None:
    try:
        return float(os.environ[name]) if os.environ.get(name) else None
    except ValueError:
        return None


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "ja", "on"}
