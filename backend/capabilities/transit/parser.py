"""Voice commands for public transport departures.

"wann fährt die U2", "wann kommt der 25er", "nächste U-Bahn", "Abfahrten",
"when is the next U2".
"""
import re

_TRIGGER_RE = re.compile(
    r"\b(?:wann\s+(?:fährt|faehrt|kommt|geht)|nächste[nrs]?\s+(?:u-?bahn|bim|straßenbahn|strassenbahn|bus|öffi\w*)"
    r"|abfahrt\w*|öffis?|oeffis?|when\s+(?:is|does)\s+the\s+next|next\s+(?:train|tram|bus|subway)|departures?)\b",
    re.IGNORECASE,
)


def parse_transit(text_lower: str) -> dict | None:
    if not _TRIGGER_RE.search(text_lower):
        return None
    line = None
    # Only look for a line number after the trigger words ("wann fährt die U2").
    tail = _TRIGGER_RE.split(text_lower, maxsplit=1)[-1]
    m = re.search(r"\b(u\s?[1-6])\b|\b(\d{1,3}[a-z]?)(?:er)?\b", tail)
    if m:
        line = (m.group(1) or m.group(2) or "").replace(" ", "").upper()
    return {
        "action": "query_transit",
        "target": line,
        "transit_line": line,
        "app_name": "Öffis",
        "window_title": None, "window_class": None, "flatpak_id": None,
        "layout": None, "desktop": None, "monitor": None,
    }
