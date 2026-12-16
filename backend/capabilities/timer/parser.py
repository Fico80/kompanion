"""Timers and short reminders.

Durations are found anywhere in the sentence and summed ("1 Stunde 30 Minuten"),
so any phrasing works: "Timer 5 Minuten", "mach einen Timer für fünf Minuten",
"stell einen 10-Minuten-Timer", "Eieruhr 4 Minuten", "weck mich in 20 Minuten",
"erinnere mich in einer halben Stunde an die Wäsche", "set a 5 minute timer".
Also: "erinnere mich um 15 Uhr an X" (today, next occurrence), "Timer abbrechen",
"wie lange läuft der Timer noch".
Whatever is left after removing durations and filler words becomes the label.
"""
import re
from datetime import datetime, timedelta

from shared.numbers import NUMBER_PATTERN, parse_number

_TRIGGER_RE = re.compile(
    r"\b(?:timer|countdown|eieruhr|kurzzeitwecker|erinner\w*|remind\s+me|reminder|alarm|wecker"
    r"|weck\w*\s+mich|wake\s+me|sag\w*\s+(?:mir\s+)?(?:in|nach)\b.*\bbescheid)\b",
    re.IGNORECASE,
)

# Longest alternatives first; the lookahead stops "minutes" matching as "minute" + "s".
_UNIT = (r"(?P<unit>stunden|stunde|std\.?|hours|hour|hrs|hr|h|minuten|minute|minutes|mins|min\.?|m"
         r"|sekunden|sekunde|seconds|second|secs|sec|sek\.?|s)(?![a-zäöüß])")
# "5 Minuten", "fünf Minuten", "1,5 Stunden", "10-Minuten", "a 5 minute"
_AMOUNT_RE = re.compile(rf"\b(?P<num>\d+(?:[.,]\d+)?|{NUMBER_PATTERN})\s*-?\s*{_UNIT}", re.IGNORECASE)
_FRACTIONS = [
    (re.compile(r"\b(?:eine?n?\s+)?(?:dreiviertel|drei\s+viertel)\s*stunde\b", re.I), 2700),
    (re.compile(r"\b(?:eine?n?\s+)?(?:viertelstunde|viertel\s+stunde)\b|\ba\s+quarter\s+(?:of\s+an\s+)?hour\b", re.I), 900),
    (re.compile(r"\b(?:eineinhalb|anderthalb|eindreiviertel)\s+stunden?\b|\b(?:an?\s+)?hour\s+and\s+a\s+half\b", re.I), 5400),
    (re.compile(r"\b(?:eine?r?n?\s+)?halbe?n?\s+stunde\b|\bhalf\s+an?\s+hour\b", re.I), 1800),
    (re.compile(r"\b(?:eine?r?n?|an?|one)\s+stunde\b|\b(?:an?|one)\s+hour\b", re.I), 3600),
    (re.compile(r"\b(?:eine?r?n?|an?|one)\s+minute\b", re.I), 60),
]
_AT_TIME_RE = re.compile(
    r"\b(?:um|at)\s+(?P<h>\d{1,2})(?:[:.](?P<m>\d{2}))?\s*(?:uhr|h\b)?\s*(?P<ampm>am|pm)?", re.IGNORECASE)
_DATE_WORDS_RE = re.compile(
    r"\b(?:morgen|übermorgen|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag|woche"
    r"|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday|week|\d{1,2}\.\s*\d{1,2}\.)", re.IGNORECASE)

_CANCEL_RE = re.compile(r"\b(?:abbrech\w*|stopp?\w*|lösch\w*|beend\w*|aus|cancel|stop|delete|clear)\b", re.IGNORECASE)
_QUERY_RE = re.compile(r"\b(?:wie\s+lange|wieviel|wie\s+viel|noch|läuft|laufen|status|how\s+long|left|remaining)\b",
                       re.IGNORECASE)

# Words that only express "set a timer" and never belong in the label.
_FILLER_RE = re.compile(
    r"\b(?:bitte|mal|doch|kannst|könntest|du|mir|mich|mach\w*|stell\w*|setz\w*|start\w*|erstell\w*|leg\w*"
    r"|einen|eine|ein|einer|den|der|die|das|neuen?|timer|countdown|eieruhr|kurzzeitwecker|wecker|alarm"
    r"|erinner\w*|erinnerung|weck\w*|sag\w*|bescheid|in|nach|auf|von|mit|lang|lange|für|um|uhr|ab|an"
    r"|please|can|you|set|start|make|create|a|an|the|timer|reminder|remind|me|wake|in|for|at|of|up|to|about)\b",
    re.IGNORECASE,
)


def _seconds(num: str, unit: str) -> int:
    num = num.lower()
    value = float(num.replace(",", ".")) if re.match(r"^\d", num) else parse_number(num)
    unit = unit.lower()
    if unit.startswith(("st", "h")):
        return int(value * 3600)
    if unit.startswith("m"):
        return int(value * 60)
    return int(value)


def _duration(text: str) -> tuple[int, str]:
    """Total seconds of all duration phrases, and the text with them removed."""
    total = 0
    for pattern, seconds in _FRACTIONS:
        if pattern.search(text):
            total += seconds
            text = pattern.sub(" ", text)
    for m in _AMOUNT_RE.finditer(text):
        total += _seconds(m.group("num"), m.group("unit"))
    text = _AMOUNT_RE.sub(" ", text)
    return total, text


def _until(text: str) -> tuple[int, str]:
    """'um 15 Uhr' / 'at 3 pm' -> seconds until the next occurrence (today or tomorrow)."""
    m = _AT_TIME_RE.search(text)
    if not m or _DATE_WORDS_RE.search(text):
        return 0, text   # dated reminders belong to tasks/calendar
    hour, minute = int(m.group("h")), int(m.group("m") or 0)
    if m.group("ampm"):
        hour = hour % 12 + (12 if m.group("ampm").lower() == "pm" else 0)
    if hour > 23 or minute > 59:
        return 0, text
    now = datetime.now()
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return int((target - now).total_seconds()), text[:m.start()] + " " + text[m.end():]


def _label(rest: str) -> str:
    rest = re.sub(r"\b(?:dass|that)\s+ich\b", " ", rest, flags=re.IGNORECASE)
    rest = _FILLER_RE.sub(" ", rest)
    rest = re.sub(r"[-–,.!?:;]+", " ", rest)
    rest = re.sub(r"\s+", " ", rest).strip()
    rest = re.sub(r"^(?:ans|zum|zur|wegen)\s+", "", rest, flags=re.IGNORECASE)
    return rest if len(rest) > 1 else ""


def _result(action: str, seconds: int = 0, label: str = "") -> dict:
    if action == "set_timer":
        mins, secs = divmod(seconds, 60)
        length = f"{mins}min" if mins else f"{secs}s"
        app_name = f"Timer {length}" + (f" — {label}" if label else "")
    else:
        app_name = "Timer"
    return {
        "action": action,
        "target": str(seconds) if action == "set_timer" else None,
        "app_name": app_name,
        "timer_label": label,
        "window_title": None, "window_class": None, "flatpak_id": None,
        "layout": None, "desktop": None, "monitor": None,
    }


def parse_timer(text_lower: str, text_original: str) -> dict | None:
    if not _TRIGGER_RE.search(text_lower):
        return None

    seconds, rest = _duration(text_original)
    if not seconds:
        seconds, rest = _until(text_original)
    if seconds:
        return _result("set_timer", seconds, _label(rest))

    # No duration: managing running timers ("Timer abbrechen", "wie lange läuft der Timer noch").
    if re.search(r"\b(?:timer|countdown|eieruhr)\b", text_lower):
        if _CANCEL_RE.search(text_lower):
            return _result("timer_cancel")
        if _QUERY_RE.search(text_lower):
            return _result("timer_query")
    return None
