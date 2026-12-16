"""Stop only configured, user-owned local model servers; restore their exact commands.

Optionally starts programs from GAMING_LAUNCH (e.g. Steam minimized) once the GPU is free.

Servers restarted here run in their own session (they survive a backend restart), so
run.sh doesn't know them. Each one is recorded in the state file ("launched": pid +
start time + binary) and run.sh stops exactly those on exit via stop_launched().
"""
import json
import os
import shlex
import shutil
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import psutil
import requests

from shared.paths import DATA_DIR

STATE_FILE = DATA_DIR / "gaming-mode.json"
_LOCK = threading.Lock()
_BUSY = False
_CHILDREN = []


def _specs():
    home = Path.home()
    result = {}
    for key, label, url_key, binary_key, default in [
        ("llama", "Sprachmodell", "LLM_BASE_URL", "LLAMA_SERVER", home / "llama.cpp/build/bin/llama-server"),
        ("whisper", "Spracherkennung", "WHISPER_BASE_URL", "WHISPER_SERVER", home / "whisper.cpp/build/bin/whisper-server"),
    ]:
        try:
            url = urlsplit(os.environ.get(url_key, ""))
            if url.scheme not in {"http", "https"} or url.hostname not in {"localhost", "127.0.0.1", "::1"}:
                continue
            port = url.port or (443 if url.scheme == "https" else 80)
            host = f"[{url.hostname}]" if ":" in url.hostname else url.hostname
            result[key] = {"label": label, "binary": str(Path(os.environ.get(binary_key, str(default))).expanduser().resolve()),
                           "port": port, "health": f"{url.scheme}://{host}:{port}/health"}
        except ValueError:
            continue
    return result


def _load():
    try:
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if isinstance(state, dict) and isinstance(state.get("resume"), dict):
            return state
    except (OSError, ValueError):
        pass
    return {"enabled": False, "resume": {}, "error": ""}


def _save(state):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = STATE_FILE.with_suffix(".tmp")
    # Commands may contain private server options. Keep the recovery record owner-only.
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(temp, STATE_FILE)


def _port(command):
    for i, value in enumerate(command):
        if value in {"--port", "-p"} and i + 1 < len(command):
            try:
                return int(command[i + 1])
            except ValueError:
                return None
        if value.startswith("--port="):
            try:
                return int(value.split("=", 1)[1])
            except ValueError:
                return None
    # Both server binaries default to 8080.
    return 8080


def _valid_command(command, spec):
    return (isinstance(command, list) and bool(command) and all(isinstance(a, str) for a in command)
            and str(Path(command[0]).resolve()) == spec["binary"] and _port(command) == spec["port"])


def _find_all(specs):
    """Matching server processes for several specs with ONE pass over the process table."""
    found = {key: [] for key in specs}
    by_binary = {}
    for key, spec in specs.items():
        by_binary.setdefault(spec["binary"], []).append((key, spec))
    for process in psutil.process_iter(["exe", "cmdline", "uids", "status"]):
        try:
            info = process.info
            if (info["uids"].real != os.getuid() or info["status"] == psutil.STATUS_ZOMBIE or not info["exe"]):
                continue
            for key, spec in by_binary.get(str(Path(info["exe"]).resolve()), []):
                if _valid_command(info["cmdline"], spec):
                    found[key].append(process)
        except (psutil.Error, OSError):
            continue
    return found


def _find(spec):
    return _find_all({"_": spec})["_"]


def _ready(spec):
    try:
        with requests.Session() as session:
            session.trust_env = False
            return session.get(spec["health"], timeout=0.4).status_code == 200
    except requests.RequestException:
        return False


def status():
    # Reap children started by this backend without disturbing live processes.
    _CHILDREN[:] = [p for p in _CHILDREN if p.poll() is None]
    state = _load()
    servers = []
    specs = _specs()
    processes = _find_all(specs)
    for key, spec in specs.items():
        running = bool(processes[key])
        ready = running and _ready(spec)
        servers.append({"id": key, "label": spec["label"],
                        "state": "ready" if ready else "starting" if running else "stopped",
                        "resume": key in state["resume"]})
    return {"enabled": state["enabled"], "busy": _BUSY, "error": state.get("error", ""),
            "available": bool(servers), "servers": servers,
            "next_enabled": state.get("target", not state["enabled"]) if state.get("error") else not state["enabled"]}


def _remember_launched(state, key, pid, binary):
    """Note a server started by us, so run.sh can stop it on exit (pid + start time = identity)."""
    try:
        created = psutil.Process(pid).create_time()
    except (psutil.Error, TypeError, ValueError):
        return
    records = [r for r in state.get("launched", []) if r.get("key") != key]
    records.append({"key": key, "pid": pid, "create_time": created, "binary": binary})
    state["launched"] = records


def stop_launched(timeout=8):
    """Stop the servers this backend restarted after Gaming mode (called by run.sh on exit).

    Only processes that still match pid, start time, binary and user are touched; a reused
    PID or a server started by hand is left alone. Returns how many were stopped.
    """
    state = _load()
    stopped = 0
    keep = []
    for record in state.get("launched", []):
        try:
            process = psutil.Process(int(record["pid"]))
            same = (abs(process.create_time() - float(record["create_time"])) < 1.0
                    and process.uids().real == os.getuid()
                    and str(Path(process.exe()).resolve()) == record["binary"])
            if not same:
                continue          # PID was reused by something else: forget the record
            process.terminate()
            try:
                process.wait(timeout=timeout)
            except psutil.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            stopped += 1
        except (psutil.NoSuchProcess, KeyError, TypeError, ValueError):
            continue              # already gone / broken record
        except psutil.Error:
            keep.append(record)   # e.g. access denied: keep it for the next attempt
    if state.get("launched") or keep:
        state["launched"] = keep
        _save(state)
    return stopped


def _launch_apps():
    """Start the programs from GAMING_LAUNCH (";"-separated, e.g. "steam -silent") that aren't running yet.

    Runs after the model servers are stopped, so the GPU memory is already free.
    """
    started = []
    commands = []
    for entry in os.environ.get("GAMING_LAUNCH", "").split(";"):
        try:
            if entry.strip():
                commands.append(shlex.split(entry))
        except ValueError:   # unbalanced quotes: skip this entry
            continue
    if not commands:
        return started
    running = set()
    for process in psutil.process_iter(["name", "uids"]):
        try:
            if process.info["uids"].real == os.getuid():
                running.add(process.info["name"])
        except (psutil.Error, AttributeError):
            continue
    for command in commands:
        name = Path(command[0]).name
        if name in running or not shutil.which(command[0]):
            continue
        try:
            _CHILDREN.append(subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                              stderr=subprocess.DEVNULL, start_new_session=True))
            started.append(name)
        except OSError:
            continue
    return started


def set_enabled(enabled):
    global _BUSY
    if not _LOCK.acquire(blocking=False):
        raise RuntimeError("Der Gaming-Modus wird gerade umgeschaltet.")
    _BUSY = True
    try:
        state = _load()
        specs = _specs()
        if not specs:
            raise ValueError("Keine lokalen KI-Server konfiguriert.")
        errors = []
        state["error"] = ""
        state["target"] = enabled
        if enabled:
            state["enabled"] = True
            # Save every recovery command before stopping any server.
            processes = []
            for key, spec in specs.items():
                for process in _find(spec):
                    state["resume"][key] = {"command": process.cmdline(), "cwd": process.cwd()}
                    processes.append((spec, process))
            _save(state)
            for spec, process in processes:
                try:
                    # psutil checks process identity before sending a signal (PID reuse).
                    process.terminate()
                    try:
                        process.wait(timeout=8)
                    except psutil.TimeoutExpired:
                        # A server busy loading/unloading a model can ignore SIGTERM; the GPU memory must be freed.
                        process.kill()
                        process.wait(timeout=5)
                except psutil.NoSuchProcess:
                    pass
                except (psutil.Error, OSError):
                    errors.append(f'{spec["label"]} konnte nicht gestoppt werden. Erneut versuchen.')
            _launch_apps()
        else:
            launched = {}
            failed = set()
            for key, record in list(state["resume"].items()):
                spec = specs.get(key)
                if not spec or not _valid_command(record.get("command"), spec):
                    errors.append("Server-Konfiguration geändert. Wiederherstellung prüfen.")
                    failed.add(key)
                    continue
                try:
                    if not _find(spec):
                        log = STATE_FILE.parent / f"gaming-{key}.log"
                        with log.open("ab") as output:
                            child = subprocess.Popen(record["command"], cwd=record.get("cwd"),
                                                     stdin=subprocess.DEVNULL, stdout=output,
                                                     stderr=subprocess.STDOUT, start_new_session=True)
                        _CHILDREN.append(child)
                        launched[key] = child
                        _remember_launched(state, key, child.pid, spec["binary"])
                except (OSError, ValueError):
                    failed.add(key)
                    errors.append(f'{spec["label"]} konnte nicht gestartet werden.')
            deadline = time.monotonic() + 45
            pending = {key for key in state["resume"] if key in specs and key not in failed}
            while pending and time.monotonic() < deadline:
                for key in list(pending):
                    if _find(specs[key]) and _ready(specs[key]):
                        pending.remove(key)
                        del state["resume"][key]
                        _save(state)
                    elif key in launched and launched[key].poll() is not None:
                        pending.remove(key)
                        errors.append(f'{specs[key]["label"]} wurde beim Start beendet. Server-Log prüfen.')
                if pending:
                    time.sleep(0.4)
            if pending:
                errors.append("Modelle sind noch nicht bereit. Erneut versuchen; laufende Server werden nicht doppelt gestartet.")
            state["enabled"] = bool(state["resume"])
        state["error"] = " ".join(dict.fromkeys(errors))
        _save(state)
    finally:
        _BUSY = False
        _LOCK.release()
    return status()

