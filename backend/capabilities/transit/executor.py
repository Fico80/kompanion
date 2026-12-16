"""Wiener Linien real-time departures (public OGD API, no key) for configured stops."""
import json
import os
import threading
import time

import requests

from shared.i18n import lang
from shared.paths import config_file

API_URL = "https://www.wienerlinien.at/ogd_realtime/monitor"
CONFIG_FILE = config_file("transit.json")
_CACHE_TTL = 20          # seconds; the API itself updates roughly every 15-30 s
_cache: dict = {"at": 0.0, "data": None}
_config_cache: dict = {"mtime": None, "stops": []}
_lock = threading.Lock()


def load_stops() -> list[dict]:
    """Configured stops (re-read when config/transit.json changes)."""
    try:
        mtime = os.path.getmtime(CONFIG_FILE)
    except OSError:
        return []
    if _config_cache["mtime"] != mtime:
        try:
            with open(CONFIG_FILE, encoding="utf-8") as f:
                stops = json.load(f).get("stops", [])
        except (OSError, ValueError):
            stops = []
        _config_cache.update(mtime=mtime, stops=[
            {"name": s.get("name", "?"), "rbl": [int(r) for r in s.get("rbl", [])],
             "lines": [str(x).upper() for x in s.get("lines", [])]}
            for s in stops if s.get("rbl")
        ])
    return _config_cache["stops"]


def _parse_monitors(payload: dict, stops: list[dict]) -> dict:
    by_rbl: dict[int, list[dict]] = {}
    for monitor in payload.get("data", {}).get("monitors", []):
        rbl = monitor.get("locationStop", {}).get("properties", {}).get("attributes", {}).get("rbl")
        for line in monitor.get("lines", []):
            departures = line.get("departures", {}).get("departure", [])
            countdowns = [d.get("departureTime", {}).get("countdown") for d in departures]
            by_rbl.setdefault(int(rbl), []).append({
                "line": line.get("name", ""),
                "towards": " ".join((line.get("towards") or "").split()).title()
                if (line.get("towards") or "").isupper() else " ".join((line.get("towards") or "").split()),
                "type": line.get("type", ""),
                "realtime": bool(line.get("realtimeSupported")),
                "departures": [c for c in countdowns if isinstance(c, int)][:4],
            })

    result_stops = []
    shown_lines = set()
    for stop in stops:
        lines = []
        for rbl in stop["rbl"]:
            for entry in by_rbl.get(rbl, []):
                if stop["lines"] and entry["line"].upper() not in stop["lines"]:
                    continue
                lines.append(entry)
                shown_lines.add(entry["line"])
        lines.sort(key=lambda l: (l["line"], l["departures"][0] if l["departures"] else 999))
        result_stops.append({"name": stop["name"], "lines": lines})

    disruptions = [
        {"title": t.get("title", ""), "description": t.get("description", ""),
         "lines": t.get("relatedLines", [])}
        for t in payload.get("data", {}).get("trafficInfos", []) or []
        if set(t.get("relatedLines", [])) & shown_lines
    ]
    return {"stops": result_stops, "disruptions": disruptions, "updated": time.time()}


def get_departures() -> dict:
    """{configured, stops: [{name, lines: [{line, towards, departures[min]}]}], disruptions}."""
    stops = load_stops()
    if not stops:
        return {"configured": False, "stops": [], "disruptions": []}
    with _lock:
        if _cache["data"] and time.time() - _cache["at"] < _CACHE_TTL:
            return _cache["data"]
        params = [("stopId", r) for s in stops for r in s["rbl"]]
        params.append(("activateTrafficInfo", "stoerungkurz"))
        try:
            resp = requests.get(API_URL, params=params, timeout=8,
                                headers={"User-Agent": "kompanion/1.0"})
            resp.raise_for_status()
            data = {"configured": True, **_parse_monitors(resp.json(), stops)}
        except (requests.RequestException, ValueError) as exc:
            return {"configured": True, "stops": [], "disruptions": [], "error": str(exc)[:200]}
        _cache.update(at=time.time(), data=data)
        return data


# -- Voice --------------------------------------------------------------------

def _minutes_text(deps: list[int], de: bool) -> str:
    if not deps:
        return "keine Abfahrten" if de else "no departures"
    parts = ["jetzt" if d == 0 else f"{d}" for d in deps[:3]]
    unit = " Minuten" if de else " min"
    return ", ".join(parts) + (unit if parts[-1] != "jetzt" else "")


def execute(parsed: dict) -> dict | None:
    if parsed.get("action") != "query_transit":
        return None
    de = lang(parsed) == "de"
    data = get_departures()
    if not data["configured"]:
        return {"success": False, "message": "Keine Haltestellen eingerichtet (config/transit.json)."
                if de else "No stops configured (config/transit.json)."}
    if data.get("error"):
        return {"success": False, "message": f"Wiener Linien nicht erreichbar: {data['error']}"
                if de else f"Wiener Linien unavailable: {data['error']}"}
    wanted = (parsed.get("transit_line") or "").upper()
    lines = []
    for stop in data["stops"]:
        for line in stop["lines"]:
            if wanted and line["line"].upper() != wanted:
                continue
            lines.append(f"{line['line']} → {line['towards']} ({stop['name']}): {_minutes_text(line['departures'], de)}")
    if not lines:
        msg = f"Keine Abfahrten für {wanted} gefunden." if de else f"No departures for {wanted}."
        return {"success": False, "message": msg}
    return {"success": True, "message": "\n".join(lines)}
