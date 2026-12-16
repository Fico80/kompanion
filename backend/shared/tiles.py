"""User-defined command tiles for the web UI dashboard, stored in data/tiles.json."""
import json
import os

from shared.paths import data_file

TILES_FILE = data_file("tiles.json")
MAX_TILES = 48
_MAX_LEN = {"title": 60, "subtitle": 80, "command": 300}


def load_tiles() -> list[dict]:
    try:
        with open(TILES_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    return [t for t in (_clean(item) for item in data if isinstance(item, dict)) if t]


def save_tiles(tiles: list) -> list[dict]:
    """Validate and persist the full tile list (order is kept). Returns what was saved."""
    if not isinstance(tiles, list):
        raise ValueError("tiles must be a list")
    cleaned = [t for t in (_clean(item) for item in tiles if isinstance(item, dict)) if t][:MAX_TILES]
    os.makedirs(os.path.dirname(TILES_FILE), exist_ok=True)
    tmp = f"{TILES_FILE}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cleaned, f, ensure_ascii=False, indent=2)
    os.replace(tmp, TILES_FILE)
    return cleaned


def _clean(item: dict) -> dict | None:
    tile = {key: str(item.get(key) or "").strip()[:limit] for key, limit in _MAX_LEN.items()}
    if not tile["command"]:
        return None
    if not tile["title"]:
        tile["title"] = tile["command"][:_MAX_LEN["title"]]
    return tile
