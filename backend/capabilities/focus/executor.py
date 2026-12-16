"""Focus timer (Pomodoro) shared by voice and dashboard.

Phases: idle -> focus (N min, notifications muted via KDE "Do not disturb")
-> break (M min) -> idle. State lives in the backend so the web UI and voice
commands always see the same timer.
"""
import os
import subprocess
import threading
import time
from datetime import date, datetime

from shared.i18n import lang

_lock = threading.Lock()
_state: dict = {
    "phase": "idle",     # idle | focus | break
    "started_at": 0.0,
    "ends_at": 0.0,
    "duration": 0,       # seconds of the current phase
    "rounds_day": "",
    "rounds": 0,         # finished focus rounds today
}
_timer: threading.Timer | None = None


def _minutes(env: str, default: int) -> int:
    try:
        return max(1, min(int(os.environ.get(env, default)), 180))
    except ValueError:
        return default


def default_focus_minutes() -> int:
    return _minutes("FOCUS_MINUTES", 25)


def default_break_minutes() -> int:
    return _minutes("BREAK_MINUTES", 5)


# -- KDE "Do not disturb" ---------------------------------------------------

def _set_do_not_disturb(until: float | None) -> None:
    """Plasma stores DND in plasmanotifyrc; --notify makes plasmashell apply it at once."""
    args = ["kwriteconfig6", "--file", "plasmanotifyrc", "--group", "DoNotDisturb", "--key", "Until"]
    if until is None:
        args += ["--delete"]
    else:
        args += [datetime.fromtimestamp(until).strftime("%Y,%-m,%-d,%-H,%-M,%-S")]
    try:
        subprocess.run(args + ["--notify"], capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass  # not on KDE: the timer still works, just without muting


def _notify(title: str, message: str) -> None:
    try:
        subprocess.run(["notify-send", "-u", "normal", "-t", "10000", title, message],
                       capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass


# -- State machine ------------------------------------------------------------

def _reset_rounds_if_new_day() -> None:
    today = date.today().isoformat()
    if _state["rounds_day"] != today:
        _state.update(rounds_day=today, rounds=0)


def _schedule(seconds: float, callback) -> None:
    global _timer
    if _timer:
        _timer.cancel()
    _timer = threading.Timer(seconds, callback)
    _timer.daemon = True
    _timer.start()


def _enter(phase: str, minutes: int) -> None:
    now = time.time()
    _state.update(phase=phase, started_at=now, ends_at=now + minutes * 60, duration=minutes * 60)


def _on_focus_end() -> None:
    with _lock:
        if _state["phase"] != "focus":
            return
        _reset_rounds_if_new_day()
        _state["rounds"] += 1
        _set_do_not_disturb(None)
        minutes = default_break_minutes()
        _enter("break", minutes)
        _schedule(minutes * 60, _on_break_end)
        rounds = _state["rounds"]
    _notify("🎯 Fokus geschafft", f"Runde {rounds} erledigt – jetzt {minutes} Minuten Pause.")


def _on_break_end() -> None:
    with _lock:
        if _state["phase"] != "break":
            return
        _state.update(phase="idle", started_at=0.0, ends_at=0.0, duration=0)
    _notify("☕ Pause vorbei", "Bereit für die nächste Fokus-Runde?")


def start(minutes: int | None = None) -> dict:
    minutes = max(1, min(int(minutes or default_focus_minutes()), 180))
    with _lock:
        _reset_rounds_if_new_day()
        _enter("focus", minutes)
        _set_do_not_disturb(_state["ends_at"])
        _schedule(minutes * 60, _on_focus_end)
    return status()


def stop() -> dict:
    global _timer
    with _lock:
        if _timer:
            _timer.cancel()
            _timer = None
        was_focus = _state["phase"] == "focus"
        _state.update(phase="idle", started_at=0.0, ends_at=0.0, duration=0)
    if was_focus:
        _set_do_not_disturb(None)
    return status()


def status() -> dict:
    with _lock:
        _reset_rounds_if_new_day()
        remaining = max(0, round(_state["ends_at"] - time.time())) if _state["phase"] != "idle" else 0
        return {
            "phase": _state["phase"],
            "ends_at": _state["ends_at"],
            "duration": _state["duration"],
            "remaining": remaining,
            "rounds": _state["rounds"],
            "focus_minutes": default_focus_minutes(),
            "break_minutes": default_break_minutes(),
        }


# -- Voice --------------------------------------------------------------------

def _fmt(seconds: int) -> str:
    m, s = divmod(int(seconds), 60)
    return f"{m}:{s:02d}"


def execute(parsed: dict) -> dict | None:
    action = parsed.get("action")
    de = lang(parsed) == "de"
    if action == "focus_start":
        st = start(parsed.get("focus_minutes"))
        minutes = st["duration"] // 60
        msg = (f"Fokus gestartet: {minutes} Minuten. Benachrichtigungen sind stumm."
               if de else f"Focus started: {minutes} minutes. Notifications are muted.")
        return {"success": True, "message": msg}
    if action == "focus_stop":
        was = status()["phase"]
        stop()
        if was == "idle":
            return {"success": True, "message": "Es läuft kein Fokus." if de else "No focus session running."}
        return {"success": True, "message": "Fokus beendet." if de else "Focus stopped."}
    if action == "focus_status":
        st = status()
        if st["phase"] == "idle":
            msg = (f"Kein Fokus aktiv. Heute {st['rounds']} Runde(n) geschafft."
                   if de else f"No focus running. {st['rounds']} round(s) today.")
        elif st["phase"] == "focus":
            msg = f"Noch {_fmt(st['remaining'])} Fokus." if de else f"{_fmt(st['remaining'])} of focus left."
        else:
            msg = f"Pause, noch {_fmt(st['remaining'])}." if de else f"Break, {_fmt(st['remaining'])} left."
        return {"success": True, "message": msg}
    return None
