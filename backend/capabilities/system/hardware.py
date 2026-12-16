"""GPU and network stats for the dashboard (top bar polls every few seconds: keep it cheap).

GPU: AMD via amdgpu sysfs (no extra tools), NVIDIA via nvidia-smi as fallback.
Network: throughput from psutil counters (delta between two polls), connectivity from
NetworkManager (it runs its own online check, so we send nothing anywhere for that).
"""
import glob
import os
import re
import subprocess
import threading
import time

import psutil

_lock = threading.Lock()
_net_prev: dict = {}                       # iface -> (time, bytes_recv, bytes_sent, down/s, up/s)
_cache: dict = {}                          # key -> (time, value)


def _cached(key: str, ttl: float, fn):
    with _lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
    value = fn()
    with _lock:
        _cache[key] = (time.time(), value)
    return value


def _read(path: str) -> str | None:
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


def _num(path: str) -> float | None:
    raw = _read(path)
    try:
        return float(raw) if raw is not None else None
    except ValueError:
        return None


# -- GPU -------------------------------------------------------------------------

def _amd_card() -> str | None:
    for dev in sorted(glob.glob("/sys/class/drm/card[0-9]*/device")):
        if os.path.exists(f"{dev}/gpu_busy_percent"):
            return dev
    return None


def _amd_name(dev: str) -> str:
    """"Radeon RX 6600" from lspci's "Navi 23 [Radeon RX 6600/6600 XT/6600M]"."""
    slot = os.path.basename(os.path.realpath(dev))
    try:
        out = subprocess.run(["lspci", "-mm", "-s", slot], capture_output=True, text=True, timeout=2).stdout
        model = re.findall(r'"([^"]*)"', out)[2]
        m = re.search(r"\[([^\]]+)\]", model)
        return (m.group(1) if m else model).split("/")[0].strip()
    except (OSError, subprocess.SubprocessError, IndexError):
        return "AMD GPU"


def _amd_stats(dev: str) -> dict:
    hwmon = next(iter(glob.glob(f"{dev}/hwmon/hwmon*")), "")
    temps = {}
    for label_path in glob.glob(f"{hwmon}/temp*_label"):
        value = _num(label_path.replace("_label", "_input"))
        if value is not None:
            temps[_read(label_path)] = round(value / 1000)
    power = _num(f"{hwmon}/power1_average") or _num(f"{hwmon}/power1_input")
    used, total = _num(f"{dev}/mem_info_vram_used"), _num(f"{dev}/mem_info_vram_total")
    return {
        "name": _cached("gpu_name", 3600, lambda: _amd_name(dev)),
        "load": round(_num(f"{dev}/gpu_busy_percent") or 0),
        "vram_used": round(used / 1e9, 1) if used else None,
        "vram_total": round(total / 1e9, 1) if total else None,
        "vram": round(used / total * 100) if used and total else None,
        "temp": temps.get("edge") or next(iter(temps.values()), None),
        "temp_hotspot": temps.get("junction"),
        "power": round(power / 1e6) if power else None,
        "fan_rpm": int(_num(f"{hwmon}/fan1_input") or 0) if hwmon else None,
    }


def _nvidia_stats() -> dict | None:
    fields = "name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw"
    try:
        out = subprocess.run(["nvidia-smi", f"--query-gpu={fields}", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=2)
        name, load, used, total, temp, power = [v.strip() for v in out.stdout.splitlines()[0].split(",")]
        used_gb, total_gb = float(used) / 1024, float(total) / 1024
        return {"name": name, "load": round(float(load)), "vram_used": round(used_gb, 1),
                "vram_total": round(total_gb, 1), "vram": round(used_gb / total_gb * 100),
                "temp": round(float(temp)), "temp_hotspot": None,
                "power": round(float(power)) if power not in ("", "[N/A]") else None, "fan_rpm": None}
    except (OSError, subprocess.SubprocessError, ValueError, IndexError, ZeroDivisionError):
        return None


def gpu_stats() -> dict | None:
    dev = _amd_card()
    return _amd_stats(dev) if dev else _nvidia_stats()


# -- Network ---------------------------------------------------------------------

def _default_iface() -> str | None:
    """Interface of the default route (/proc/net/route: destination 00000000)."""
    try:
        with open("/proc/net/route") as f:
            for line in f.readlines()[1:]:
                parts = line.split()
                if len(parts) > 1 and parts[1] == "00000000":
                    return parts[0]
    except OSError:
        pass
    return None


def _connectivity() -> str:
    """full | limited | portal | none | unknown (NetworkManager's own check)."""
    try:
        out = subprocess.run(["nmcli", "networking", "connectivity"], capture_output=True, text=True, timeout=2)
        return out.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _wifi_signal() -> tuple[str | None, int | None]:
    try:
        out = subprocess.run(["nmcli", "-t", "-f", "IN-USE,SIGNAL,SSID", "device", "wifi"],
                             capture_output=True, text=True, timeout=3).stdout
        for line in out.splitlines():
            if line.startswith("*"):
                _, signal, ssid = line.split(":", 2)
                return ssid.replace("\\:", ":"), int(signal)
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return None, None


def net_stats() -> dict:
    """Connection state + current throughput of the default interface (bytes/s since last poll)."""
    iface = _default_iface()
    state = _cached("connectivity", 10, _connectivity)
    if not iface:
        return {"online": False, "state": "none" if state in ("full", "unknown") else state,
                "iface": None, "type": None, "down": 0, "up": 0}
    wifi = os.path.isdir(f"/sys/class/net/{iface}/wireless")
    counters = psutil.net_io_counters(pernic=True).get(iface)
    down = up = 0
    if counters:
        now = time.time()
        with _lock:
            prev = _net_prev.get(iface)
            if prev and now - prev[0] < 1.0:
                down, up = prev[3], prev[4]   # polled twice in a row (top bar + details): reuse
            else:
                if prev:
                    down = max(0, round((counters.bytes_recv - prev[1]) / (now - prev[0])))
                    up = max(0, round((counters.bytes_sent - prev[2]) / (now - prev[0])))
                _net_prev[iface] = (now, counters.bytes_recv, counters.bytes_sent, down, up)
    result = {"online": state in ("full", "unknown"), "state": state, "iface": iface,
              "type": "wifi" if wifi else "ethernet", "down": down, "up": up}
    if wifi:
        result["ssid"], result["signal"] = _cached("wifi", 15, _wifi_signal)
    return result


def _ping(host: str = "1.1.1.1") -> float | None:
    try:
        out = subprocess.run(["ping", "-c", "1", "-W", "1", host], capture_output=True, text=True, timeout=3,
                             env={**os.environ, "LC_ALL": "C"})   # "time=" instead of "Zeit="
        m = re.search(r"time=([\d.]+)", out.stdout)
        return round(float(m.group(1))) if m else None
    except (OSError, subprocess.SubprocessError):
        return None


def net_details() -> dict:
    """Extra info for the expanded view: IP, link speed, totals, latency."""
    info = net_stats()
    iface = info.get("iface")
    if iface:
        addrs = psutil.net_if_addrs().get(iface, [])
        info["ip"] = next((a.address for a in addrs if a.family.name == "AF_INET"), None)
        speed = _num(f"/sys/class/net/{iface}/speed")
        info["link_mbps"] = int(speed) if speed and speed > 0 else None
        counters = psutil.net_io_counters(pernic=True).get(iface)
        if counters:
            info["total_down"], info["total_up"] = counters.bytes_recv, counters.bytes_sent
    info["ping_ms"] = _cached("ping", 10, _ping) if info["online"] else None
    return info
