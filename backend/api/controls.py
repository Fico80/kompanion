"""Desktop controls for the dashboard: media player, volume, brightness, system stats."""
import subprocess
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from capabilities.audio import devices as audio_devices
from capabilities.audio import executor as audio_exec
from capabilities.brightness import executor as brightness_exec
from capabilities.system import executor as system_exec

router = APIRouter(prefix="/api", tags=["controls"])

_MEDIA_ACTIONS = {"play-pause", "next", "previous"}


class VolumeRequest(BaseModel):
    value: int | None = None
    muted: bool | None = None


class DeviceRequest(BaseModel):
    name: str


class BrightnessRequest(BaseModel):
    value: int
    monitor: int | None = None  # 0 = left, 1 = right, None = both


@router.get("/media")
def media_status():
    return {"media": audio_exec.get_media_status()}


@router.post("/media/{action}")
def media_control(action: str):
    if action not in _MEDIA_ACTIONS:
        raise HTTPException(400, "unknown media action")
    result = subprocess.run(["playerctl", action], capture_output=True, text=True)
    return {"ok": result.returncode == 0, "media": audio_exec.get_media_status()}


@router.get("/volume")
def volume_status():
    volume, muted = audio_exec.get_volume_state()
    mic_volume, mic_muted = audio_devices.get_mic_state()
    return {"volume": volume, "muted": muted, "mic": {"volume": mic_volume, "muted": mic_muted}}


@router.post("/volume")
def volume_set(req: VolumeRequest):
    if req.muted is not None:
        subprocess.run(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "1" if req.muted else "0"])
    if req.value is not None:
        value = max(0, min(int(req.value), 100))
        subprocess.run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{value}%"])
    return volume_status()


@router.post("/mic")
def mic_set(req: VolumeRequest):
    audio_devices.set_mic(req.value, req.muted)
    return volume_status()


@router.get("/audio/devices")
def audio_device_list():
    return {"outputs": audio_devices.list_devices("output"), "inputs": audio_devices.list_devices("input")}


@router.post("/audio/{kind}")
def audio_device_set(kind: str, req: DeviceRequest):
    if kind not in ("output", "input"):
        raise HTTPException(404, "kind must be output or input")
    try:
        audio_devices.set_default(kind, req.name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return audio_device_list()


@router.get("/brightness")
def brightness_status():
    # ddcutil takes ~1 s per monitor, so read both in parallel.
    with ThreadPoolExecutor(max_workers=2) as pool:
        left, right = pool.map(brightness_exec.get_brightness, [0, 1])
    return {"left": left, "right": right}


@router.post("/brightness")
def brightness_set(req: BrightnessRequest):
    if req.monitor not in (None, 0, 1):
        raise HTTPException(400, "monitor must be 0, 1 or null")
    return brightness_exec.set_brightness(f"{max(0, min(req.value, 100))}%", req.monitor, "de")


@router.get("/system")
def system_stats():
    return system_exec.get_system_stats()


@router.get("/system/network")
def system_network():
    from capabilities.system import hardware
    return hardware.net_details()


@router.get("/system/processes")
def system_processes(limit: int = 8):
    return system_exec.get_top_processes(max(1, min(limit, 20)))


class GamingRequest(BaseModel):
    enabled: bool


@router.get("/gaming")
def gaming_status():
    from capabilities.gaming import executor as gaming
    return gaming.status()


@router.post("/gaming")
def gaming_toggle(req: GamingRequest):
    from capabilities.gaming import executor as gaming
    try:
        return gaming.set_enabled(req.enabled)
    except RuntimeError as exc:
        raise HTTPException(409, str(exc))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
