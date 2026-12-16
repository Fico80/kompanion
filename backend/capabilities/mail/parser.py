"""Voice/text commands about e-mail.

query_mail: "Welche neuen Mails gibt es?", "Habe ich neue E-Mails?", "check my mail"
read_mail:  "Was steht in der Mail von Max?", "Lies mir die letzte Mail vor",
            "Fasse die Mail von Amazon zusammen", "read the latest email"
"""
import re

_MAIL = r"(?:e-?mails?|mails?|posteingang|inbox)"

_READ_RE = re.compile(
    r"\b(?:lies|lese|vorlesen|was\s+steht|was\s+(?:schreibt|will|wollte)|worum\s+geht|fass\w*|zusammen\w*"
    r"|read|what\s+does|what'?s\s+in|summar\w+)\b.*\b(?:e-?mail|mail)\b"
    r"|\b(?:e-?mail|mail)\b.*\b(?:vor(?:lesen)?|zusammen(?:fassen)?|drin|steht)\b",
    re.IGNORECASE,
)

_QUERY_RE = re.compile(
    r"\b(?:neue[n]?|ungelesene[n]?|new|unread)\s+" + _MAIL + r"\b"
    r"|\b(?:welche|habe\s+ich|hab\s+ich|gibt\s+es|gibt's|gibts|any|do\s+i\s+have|check)\b.*\b" + _MAIL + r"\b"
    r"|^\W*(?:" + _MAIL + r")\W*$",
    re.IGNORECASE,
)

_SENDER_RE = re.compile(
    r"\b(?:von|vom|from)\s+(?:der\s+|dem\s+|the\s+)?(.+?)"
    r"(?:\s+(?:vor|zusammen(?:fassen)?|drin|steht|geschrieben|about|say|says))*\s*[?.!]*$",
    re.IGNORECASE,
)

# "Was schreibt Max (mir) in seiner Mail"
_WRITES_RE = re.compile(r"\bwas\s+(?:schreibt|will|wollte)\s+(?:mir\s+)?(.+?)\s+(?:in|per|mit)\b", re.IGNORECASE)

_LATEST_WORDS = {"letzte", "letzten", "neueste", "neuesten", "latest", "last", "newest", "recent"}


def parse_mail(text_lower: str, text: str) -> dict | None:
    if not re.search(r"\b(?:e-?mails?|mails?|posteingang|inbox)\b", text_lower):
        return None

    def _result(action: str, sender: str | None = None) -> dict:
        return {
            "action": action,
            "target": sender,
            "mail_sender": sender,
            "app_name": "E-Mail",
            "window_title": None,
            "window_class": None,
            "flatpak_id": None,
            "layout": None,
            "desktop": None,
            "monitor": None,
        }

    if _READ_RE.search(text_lower):
        sender = None
        m = _SENDER_RE.search(text.strip()) or _WRITES_RE.search(text.strip())
        if m:
            candidate = m.group(1).strip(" .,!?\"'„“")
            if candidate and candidate.lower() not in _LATEST_WORDS:
                sender = candidate
        return _result("read_mail", sender)

    if _QUERY_RE.search(text_lower):
        return _result("query_mail")
    return None
