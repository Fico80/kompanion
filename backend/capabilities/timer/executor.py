"""Timers: run in the backend, notify + play an alarm sound when they end.

The registry of running timers feeds the dashboard (countdown, cancel) and the
voice commands "Timer abbrechen" / "wie lange läuft der Timer noch".
"""
import os
import subprocess
import threading
import time

from shared.i18n import lang

# Running timers, so the web UI can show countdowns and cancel them.
# id -> {"id", "label", "ends_at", "duration", "_timer"}
_active: dict[str, dict] = {}
_lock = threading.Lock()

# Plasma's alarm sound first, freedesktop as fallback. TIMER_SOUND=off disables it,
# TIMER_SOUND=/path/to/file.oga uses your own.
_SOUND_CANDIDATES = [
    "/usr/share/sounds/ocean/stereo/alarm-clock-elapsed.oga",
    "/usr/share/sounds/freedesktop/stereo/alarm-clock-elapsed.oga",
    "/usr/share/sounds/freedesktop/stereo/complete.oga",
]
_SOUND_REPEATS = 2


def _sound_file() -> str | None:
    configured = os.environ.get("TIMER_SOUND", "").strip()
    if configured.lower() in ("off", "0", "false", "aus"):
        return None
    for path in ([os.path.expanduser(configured)] if configured else []) + _SOUND_CANDIDATES:
        if os.path.isfile(path):
            return path
    return None


def play_alarm() -> None:
    """Play the alarm sound (non-blocking for the caller: runs in the timer thread)."""
    sound = _sound_file()
    if not sound:
        return
    for _ in range(_SOUND_REPEATS):
        try:
            subprocess.run(["paplay", sound], capture_output=True, timeout=15)
        except (OSError, subprocess.SubprocessError):
            return


def _human(seconds: int, de: bool) -> str:
    h, rest = divmod(int(seconds), 3600)
    m, s = divmod(rest, 60)
    parts = []
    if h:
        parts.append(f"{h} Stunde{'n' if h != 1 else ''}" if de else f"{h} hour{'s' if h != 1 else ''}")
    if m:
        parts.append(f"{m} Minute{'n' if m != 1 else ''}" if de else f"{m} minute{'s' if m != 1 else ''}")
    if s and not h:
        parts.append(f"{s} Sekunde{'n' if s != 1 else ''}" if de else f"{s} second{'s' if s != 1 else ''}")
    return " ".join(parts) or ("0 Sekunden" if de else "0 seconds")


def list_timers() -> list[dict]:
    """Active timers without internals, soonest first."""
    now = time.time()
    with _lock:
        items = [
            {"id": t["id"], "label": t["label"], "ends_at": t["ends_at"],
             "duration": t["duration"], "remaining": max(0, round(t["ends_at"] - now))}
            for t in _active.values()
        ]
    return sorted(items, key=lambda t: t["ends_at"])


def cancel_timer(timer_id: str) -> bool:
    with _lock:
        entry = _active.pop(timer_id, None)
    if entry is None:
        return False
    entry["_timer"].cancel()
    return True


def set_timer(duration_seconds: int, label: str, response_lang: str = "en") -> dict:
    de = response_lang == "de"
    _id = f"{time.time():.6f}"

    def _fire():
        with _lock:
            _active.pop(_id, None)
        msg = label or ("Zeit abgelaufen!" if de else "Time is up!")
        title = "⏰ Timer abgelaufen" if de else "⏰ Timer finished"
        # critical: stays visible until dismissed, even in Do-not-disturb (focus mode)
        subprocess.run(["notify-send", "-u", "critical", "-a", "Kompanion", title, msg],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        play_alarm()

    t = threading.Timer(duration_seconds, _fire)
    t.daemon = True
    with _lock:
        _active[_id] = {
            "id": _id, "label": label or "", "duration": duration_seconds,
            "ends_at": time.time() + duration_seconds, "_timer": t,
        }
    t.start()

    suffix = f" — {label}" if label else ""
    return {"success": True, "message": f"Timer: {_human(duration_seconds, de)}{suffix}"}


def _cancel_all_or_latest(de: bool) -> dict:
    timers = list_timers()
    if not timers:
        return {"success": False, "message": "Es läuft kein Timer." if de else "No timer running."}
    # One timer: cancel it. Several: cancel the one started last (most likely meant).
    latest = max(timers, key=lambda t: t["ends_at"] - t["duration"])
    cancel_timer(latest["id"])
    name = f" „{latest['label']}“" if latest["label"] else ""
    left = len(timers) - 1
    more = (f" {left} weitere{'r' if left == 1 else ''} läuft noch." if de else f" {left} more running.") if left else ""
    return {"success": True, "message": (f"Timer{name} abgebrochen.{more}" if de else f"Timer{name} cancelled.{more}")}


def _status(de: bool) -> dict:
    timers = list_timers()
    if not timers:
        return {"success": True, "message": "Es läuft kein Timer." if de else "No timer running."}
    lines = []
    for t in timers:
        name = f"{t['label']}: " if t["label"] else ""
        lines.append(f"{name}noch {_human(t['remaining'], de)}" if de else f"{name}{_human(t['remaining'], de)} left")
    return {"success": True, "message": "\n".join(lines)}


def execute(parsed: dict) -> dict | None:
    action = parsed.get("action")
    de = lang(parsed) == "de"
    if action == "set_timer":
        return set_timer(int(parsed.get("target", 300)), parsed.get("timer_label", ""), lang(parsed))
    if action == "timer_cancel":
        return _cancel_all_or_latest(de)
    if action == "timer_query":
        return _status(de)
    return None
