import re


# What the user refers to: the clipboard content. Longest alternatives first.
_OBJ_DE = (
    r"(?:den\s+inhalt\s+(?:der|aus\s+der)\s+zwischenablage|die\s+zwischenablage|den\s+inhalt"
    r"|das\s+kopierte|den\s+text|das|es)"
)
_OBJ_EN = r"(?:the\s+clipboard|what\s+i\s+copied|the\s+text|this|it)"

_CLIPBOARD_TASKS = [
    (re.compile(rf"\bübersetze?\s+{_OBJ_DE}?\s*auf\s+(.+)", re.I), "translate_to"),
    (re.compile(rf"\bübersetze?\s+{_OBJ_DE}?\s*ins?\s+(.+)", re.I), "translate_to"),
    (re.compile(rf"\btranslate\s+{_OBJ_EN}?\s*to\s+(.+)", re.I), "translate_to"),
    (re.compile(rf"\btranslate\s+{_OBJ_EN}?\s*into\s+(.+)", re.I), "translate_to"),
    (re.compile(rf"\bübersetze?\s+{_OBJ_DE}\b", re.I), "translate"),
    (re.compile(rf"\btranslate\s+{_OBJ_EN}\b", re.I), "translate"),
    (re.compile(rf"\bfasse?\s+(?:{_OBJ_DE}|zusammen)\b", re.I), "summarize"),
    (re.compile(r"\bzusammenfassung\b", re.I), "summarize"),
    (re.compile(rf"\bsummariz[e]?\s+{_OBJ_EN}\b", re.I), "summarize"),
    (re.compile(r"\bgive\s+me\s+a\s+summary\b", re.I), "summarize"),
    (re.compile(rf"\berkl[äa]re?\s+(?:{_OBJ_DE}|mir)\b", re.I), "explain"),
    (re.compile(rf"\bwas\s+bedeutet\s+{_OBJ_DE}\b", re.I), "explain"),
    (re.compile(rf"\bexplain\s+{_OBJ_EN}\b", re.I), "explain"),
    (re.compile(r"\bwhat\s+does\s+(?:this|it)\s+mean\b", re.I), "explain"),
    (re.compile(rf"\bverbessere?\s+{_OBJ_DE}\b", re.I), "improve"),
    (re.compile(rf"\bkorrigiere?\s+{_OBJ_DE}\b", re.I), "improve"),
    (re.compile(rf"\bimprove\s+{_OBJ_EN}\b", re.I), "improve"),
    (re.compile(rf"\bfix\s+{_OBJ_EN}\b", re.I), "improve"),
    (re.compile(rf"\brewrite\s+{_OBJ_EN}\b", re.I), "improve"),
]

_LANG_ALIASES = {
    "englische": "Englisch",
    "englisch": "Englisch",
    "english": "English",
    "deutsche": "Deutsch",
    "deutsch": "Deutsch",
    "german": "German",
    "französische": "Französisch",
    "franzoesische": "Französisch",
    "französisch": "Französisch",
    "franzoesisch": "Französisch",
    "french": "French",
    "spanische": "Spanisch",
    "spanisch": "Spanisch",
    "spanish": "Spanish",
    "italienische": "Italienisch",
    "italienisch": "Italienisch",
    "italian": "Italian",
}


def _normalize_lang(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = value.strip(" .,!?:;").lower()
    return _LANG_ALIASES.get(cleaned, value.strip())


def parse_clipboard(text: str) -> dict | None:
    text_s = text.strip()
    for pattern, task in _CLIPBOARD_TASKS:
        m = pattern.search(text_s)
        if m:
            lang = _normalize_lang(m.group(1)) if task == "translate_to" and m.lastindex >= 1 else None
            return {
                "action": "clipboard_task",
                "target": task,
                "clipboard_lang": lang,
                "app_name": "Zwischenablage",
                "window_title": None,
                "window_class": None,
                "flatpak_id": None,
                "layout": None,
                "desktop": None,
                "monitor": None,
            }
    return None
