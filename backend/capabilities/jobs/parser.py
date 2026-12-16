"""Voice commands for job applications.

"Was gibt's Neues bei meinen Bewerbungen?", "Wie stehen meine Bewerbungen?",
"Bewerbungen", "any news on my job applications"
Only questions: "Notiz: Bewerbung bei X schreiben" or "Erinnere mich, die Bewerbung abzuschicken"
still go to notes / tasks / timers.
"""
import re

_TOPIC_RE = re.compile(r"\b(?:bewerbung(?:en)?|job\s*applications?|my\s+applications?)\b", re.IGNORECASE)
_QUERY_RE = re.compile(
    r"\b(?:was|wie|gibt|gibt's|gibts|neues|neuigkeiten|status|stand|stehen|steht|update|rückmeldung\w*|antwort\w*"
    r"|news|any|how|what|check|zeig\w*|überblick)\b|^\W*bewerbung(?:en)?\W*$",
    re.IGNORECASE,
)
_OTHER_INTENT_RE = re.compile(
    r"\b(?:notiz\w*|note|aufgabe\w*|todo|task|erinner\w*|remind\w*|timer|schreib\w*|abschick\w*|termin\w*"
    r"|kalender|calendar|mail\s+von|e-?mail\s+von)\b",
    re.IGNORECASE,
)


def parse_jobs(text_lower: str) -> dict | None:
    if not _TOPIC_RE.search(text_lower) or _OTHER_INTENT_RE.search(text_lower):
        return None
    if not _QUERY_RE.search(text_lower):
        return None
    return {
        "action": "query_jobs",
        "target": None,
        "app_name": "Bewerbungen",
        "window_title": None, "window_class": None, "flatpak_id": None,
        "layout": None, "desktop": None, "monitor": None,
    }
