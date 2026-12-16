"""Voice commands for habits.

"Sport erledigt", "hab heute Wasser getrunken", "Lesen abhaken" -> habit_check
(only when the sentence names an existing habit, otherwise tasks handle "erledigt")
"wie sieht es mit meinen Gewohnheiten aus" -> habit_query
"""
import re

from . import store

_DONE_RE = re.compile(
    r"\b(?:erledigt|gemacht|geschafft|abhaken|abgehakt|getrunken|gelesen|gelaufen|trainiert"
    r"|done|did|finished|completed?)\b",
    re.IGNORECASE,
)
_UNDO_RE = re.compile(r"\b(?:nicht|doch\s+nicht|rückgängig|undo|not)\b", re.IGNORECASE)
_QUERY_RE = re.compile(r"\b(?:gewohnheit\w*|habits?|streaks?|serie)\b", re.IGNORECASE)


def _result(action: str, habit: dict | None = None) -> dict:
    return {
        "action": action,
        "target": habit["name"] if habit else None,
        "habit_id": habit["id"] if habit else None,
        "app_name": "Gewohnheiten",
        "window_title": None, "window_class": None, "flatpak_id": None,
        "layout": None, "desktop": None, "monitor": None,
    }


def parse_habit(text_lower: str) -> dict | None:
    if _DONE_RE.search(text_lower):
        try:
            habit = store.find_habit(text_lower)
        except Exception:
            habit = None
        if habit:
            return _result("habit_uncheck" if _UNDO_RE.search(text_lower) else "habit_check", habit)
    if _QUERY_RE.search(text_lower):
        return _result("habit_query")
    return None
