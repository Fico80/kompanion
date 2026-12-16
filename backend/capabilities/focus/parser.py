"""Voice commands for the focus timer.

"starte Fokus", "Fokus 50 Minuten", "Pomodoro starten", "Fokus beenden",
"wie lange noch Fokus", "start focus", "stop focus".
"""
import re

from shared.numbers import parse_number as _parse_number

_FOCUS = r"(?:fokus\w*|focus|pomodoro|konzentration\w*)"
_STOP_RE = re.compile(r"\b(?:beend\w*|stopp?\w*|abbrechen|aus|stop|end|cancel)\b", re.IGNORECASE)
_STATUS_RE = re.compile(r"\b(?:wie\s+lange|wieviel|wie\s+viel|noch|status|how\s+long|left)\b", re.IGNORECASE)
_MINUTES_RE = re.compile(r"\b(\d+|\w+)\s*(?:min\w*)\b", re.IGNORECASE)


def parse_focus(text_lower: str) -> dict | None:
    if not re.search(rf"\b{_FOCUS}\b", text_lower):
        return None
    # "Fokus" inside a note/task text is not a command: require it to lead or follow a verb.
    if re.match(r"^\s*(?:notiere|notiz|merke|füge|trag|erinnere)\b", text_lower):
        return None

    def _result(action: str, minutes: int | None = None) -> dict:
        return {
            "action": action, "target": minutes, "focus_minutes": minutes, "app_name": "Fokus",
            "window_title": None, "window_class": None, "flatpak_id": None,
            "layout": None, "desktop": None, "monitor": None,
        }

    if _STOP_RE.search(text_lower):
        return _result("focus_stop")
    if _STATUS_RE.search(text_lower) and not re.search(r"\b(?:start\w*|beginn\w*)\b", text_lower):
        return _result("focus_status")

    minutes = None
    m = _MINUTES_RE.search(text_lower)
    if m:
        try:
            minutes = int(_parse_number(m.group(1)))
        except (TypeError, ValueError, KeyError):
            minutes = None
    return _result("focus_start", minutes)
