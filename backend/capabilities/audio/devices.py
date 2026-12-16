"""Audio devices: list outputs/inputs, switch the default, microphone volume/mute.

Uses pactl (PipeWire's Pulse layer) with JSON output. LC_ALL=C keeps the
descriptions ASCII and stable ("Analog Stereo" instead of localised names).
"""
import json
import os
import re
import subprocess

_ENV = {**os.environ, "LC_ALL": "C"}
_WPCTL_RE = re.compile(r"Volume:\s*([\d.]+)(\s*\[MUTED\])?")
_KIND = {"output": ("sinks", "sink"), "input": ("sources", "source")}


def _pactl(*args: str, timeout: float = 3) -> subprocess.CompletedProcess:
    return subprocess.run(["pactl", *args], capture_output=True, text=True, timeout=timeout, env=_ENV)


def _pactl_json(*what: str) -> list:
    try:
        out = _pactl("-f", "json", "list", *what)
        return json.loads(out.stdout) if out.returncode == 0 else []
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


def _label(dev: dict) -> str:
    """Short human name: monitor model for HDMI ("[Q24G2]"), else the card's name."""
    desc = dev.get("description") or dev.get("name", "")
    bracket = re.search(r"\[([^\]]+)\]\s*$", desc)
    if bracket:
        return bracket.group(1)
    props = dev.get("properties", {})
    return props.get("device.description") or props.get("device.nick") or desc


def _icon(dev: dict) -> str:
    """headset | display | camera | speaker | mic — picked by the UI for the icon."""
    props = dev.get("properties", {})
    form = props.get("device.form_factor", "")
    text = f"{dev.get('name', '')} {dev.get('description', '')}".lower()
    if form in ("headset", "headphone") or "headset" in text or "headphone" in text:
        return "headset"
    if "hdmi" in text or "displayport" in text:
        return "display"
    if form == "webcam" or "webcam" in text or "camera" in text:
        return "camera"
    return "speaker" if dev.get("_kind") == "output" else "mic"


def _default(kind: str) -> str:
    try:
        out = _pactl(f"get-default-{_KIND[kind][1]}")
        return out.stdout.strip() if out.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def list_devices(kind: str) -> list[dict]:
    """All real devices of one kind (monitor sources are skipped), default first-class flagged."""
    default = _default(kind)
    devices = []
    for dev in _pactl_json(_KIND[kind][0]):
        if (kind == "input" and dev.get("monitor_source")) or dev.get("name", "").endswith(".monitor"):
            continue   # "Monitor of …" = loopback of an output, not a microphone
        dev["_kind"] = kind
        devices.append({
            "name": dev["name"],
            "label": _label(dev),
            "icon": _icon(dev),
            "default": dev["name"] == default,
        })
    return devices


def set_default(kind: str, name: str) -> dict:
    """Make `name` the default and move running streams over (like Plasma's applet does)."""
    if kind not in _KIND:
        raise ValueError("kind must be output or input")
    names = {d["name"] for d in list_devices(kind)}
    if name not in names:
        raise ValueError("unknown device")
    _pactl(f"set-default-{_KIND[kind][1]}", name)

    if kind == "output":
        for stream in _pactl_json("sink-inputs"):
            _pactl("move-sink-input", str(stream["index"]), name)
    else:
        # Leave recorders of an output's monitor (visualisers, screen recorders) alone.
        monitors = {s["index"] for s in _pactl_json("sources") if s.get("monitor_source")}
        for stream in _pactl_json("source-outputs"):
            if stream.get("source") not in monitors:
                _pactl("move-source-output", str(stream["index"]), name)
    return {"success": True, "devices": list_devices(kind)}


def get_mic_state() -> tuple[int | None, bool]:
    """(volume %, muted) of the default microphone."""
    try:
        out = subprocess.run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SOURCE@"],
                             capture_output=True, text=True, timeout=2)
        m = _WPCTL_RE.search(out.stdout)
        if out.returncode == 0 and m:
            return round(float(m.group(1)) * 100), bool(m.group(2))
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return None, False


def set_mic(value: int | None = None, muted: bool | None = None) -> None:
    if muted is not None:
        _pactl("set-source-mute", "@DEFAULT_SOURCE@", "1" if muted else "0")
    if value is not None:
        _pactl("set-source-volume", "@DEFAULT_SOURCE@", f"{max(0, min(int(value), 100))}%")
