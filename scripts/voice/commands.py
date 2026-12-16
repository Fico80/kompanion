"""Text checks on transcripts: sleep/wait/repeat/recall words, overheard talk, context moves."""
import re

from .config import _env_int

_ASSISTANT_NAME = r"(?:jarvis|comp|komp|companion|kompanion)"


_SLEEP_COMMAND_RE = re.compile(
    r"\b(?:"
    r"(?:jarvis|comp|komp|companion|kompanion)\s+(?:aus|stopp?|stoppen|ruhe|schlaf(?:en)?|deaktivieren?|stop|sleep|quit)|"
    r"(?:geh|gehe)\s+schlafen|"
    r"(?:go\s+to\s+sleep|go\s+to\s+rest)|"
    r"schlaf\s+(?:weiter|ein)|"
    r"h[öo]r\s+auf\s+(?:zu\s+)?(?:h[öo]ren|zuzuh[öo]ren)|"
    r"stop\s+listening|stop\s+hearing|"
    r"nicht\s+mehr\s+(?:h[öo]ren|zuh[öo]ren)|"
    r"zur[üu]ck\s+(?:in\s+den\s+)?wake[-\s]?word[-\s]?modus|"
    r"back\s+to\s+wake[-\s]?word|"
    r"das\s+war'?s|that'?s\s+(?:all|it)|"
    r"goodbye|good\s+bye|"
    r"bye\s+(?:jarvis|comp|komp|companion|kompanion)|"
    r"danke(?:\s+(?:jarvis|comp|komp|companion|kompanion))?|"
    r"thanks(?:\s+(?:jarvis|comp|komp|companion|kompanion))?"
    r")\b",
    re.IGNORECASE,
)


_WAIT_COMMAND_RE = re.compile(
    r"\b(?:"
    r"warte\s+(?:kurz|mal|einen\s+moment)|"
    r"wait\s+(?:a\s+moment|a\s+sec(?:ond)?|please)|"
    r"bleib\s+(?:wach|dran|aktiv)|"
    r"stay\s+(?:active|awake|on)|"
    r"h[öo]r\s+(?:weiter\s+)?zu|"
    r"keep\s+listening|"
    r"ich\s+[üu]berlege\s+(?:kurz|noch)|"
    r"let\s+me\s+think|"
    r"hold\s+on|"
    r"moment(?:\s+bitte)?|"
    r"one\s+second|just\s+a\s+sec|"
    r"eine\s+sekunde"
    r")\b",
    re.IGNORECASE,
)


_REPEAT_COMMAND_RE = re.compile(
    r"\b(?:"
    r"nochmal|"
    r"noch\s+mal|"
    r"wiederhol(?:e|en)?(?:\s+(?:das|den\s+befehl))?|"
    r"mach\s+(?:das\s+)?noch(?:\s+ein)?mal|"
    r"gleich\s+nochmal|"
    r"do\s+(?:that\s+)?again|"
    r"repeat(?:\s+(?:that|the\s+command))?|"
    r"once\s+more|"
    r"again"
    r")\b",
    re.IGNORECASE,
)


_RECALL_COMMAND_RE = re.compile(
    r"\b(?:"
    r"was\s+(?:habe|hab|hatte)\s+ich\s+gesagt|"
    r"was\s+hast\s+du\s+verstanden|"
    r"wiederhol(?:e)?\s+was\s+ich\s+gesagt\s+habe|"
    r"sag\s+mir\s+was\s+du\s+verstanden\s+hast|"
    r"what\s+did\s+i\s+(?:say|ask)|"
    r"what\s+did\s+you\s+(?:understand|hear)|"
    r"repeat\s+what\s+i\s+said"
    r")\b",
    re.IGNORECASE,
)


def is_sleep_command(text: str) -> bool:
    """Return True for local voice commands that should end the active session."""
    return bool(_SLEEP_COMMAND_RE.search(text.strip()))


# Local control phrases ("moment", "nochmal", ...) are only honoured in short
# utterances, otherwise any overheard sentence containing them would trigger.
_LOCAL_COMMAND_MAX_WORDS = 6


def _word_count(text: str) -> int:
    return len(re.findall(r"\w+", text))


def is_wait_command(text: str) -> bool:
    """Return True for local voice commands that should keep the session open."""
    text = text.strip()
    return _word_count(text) <= _LOCAL_COMMAND_MAX_WORDS and bool(_WAIT_COMMAND_RE.search(text))


def is_repeat_command(text: str) -> bool:
    """Return True for local voice commands that should repeat a safe action."""
    text = text.strip()
    return _word_count(text) <= _LOCAL_COMMAND_MAX_WORDS and bool(_REPEAT_COMMAND_RE.search(text))


# Note dictation is the one legitimate kind of long voice input.
_DICTATION_RE = re.compile(
    r"^\W*(?:notiz|notiere|merke(?:\s+dir)?|schreib\s+auf|ergänze|füge\s+(?:zur?|in\s+die)\s+notiz"
    r"|(?:make|create|take|add)\s+a?\s*note|add\s+to\s+(?:my\s+)?note|append\s+to\s+(?:my\s+)?note|note\b)",
    re.IGNORECASE,
)


def is_overheard_conversation(text: str, max_words: int | None = None) -> bool:
    """Return True if a wake-mode transcript looks like overheard talk, not a command.

    Real commands are short ("öffne Firefox auf Desktop 2"). Transcripts with many
    words or several sentences/lines come from conversations picked up during an
    open session and must never be executed. Note dictation is exempt.
    """
    if max_words is None:
        max_words = _env_int("WAKE_MAX_COMMAND_WORDS", 25)
    text = text.strip()
    if not text or _DICTATION_RE.match(text):
        return False
    if _word_count(text) > max_words:
        return True
    lines = [line for line in text.splitlines() if line.strip()]
    return len(lines) >= 3


def is_recall_command(text: str) -> bool:
    """Return True for local voice commands that ask for the last transcript."""
    return bool(_RECALL_COMMAND_RE.search(text.strip()))


_CONTEXT_PRONOUN_RE = re.compile(
    r"\b(?:es|das|dies(?:e|es)?|ihn|sie|das\s+fenster|die\s+app|die\s+anwendung)\b",
    re.IGNORECASE,
)


def _contextual_window_command(text: str, context: dict | None):
    """Return (handled, command_or_message) for pronoun-based window commands."""
    text_l = text.lower().strip()
    has_pronoun = bool(_CONTEXT_PRONOUN_RE.search(text_l))
    if not has_pronoun:
        return False, ""

    if not context:
        if re.search(r"\b(links|rechts|vollbild|maximier|größer|schlie[sß]|mach|schieb|verschieb|monitor|bildschirm|arbeitsfläche|desktop|workspace|fläche)\b", text_l):
            return True, "I do not know which window you mean yet."
        return False, ""

    app_ref = context.get("app_ref") or context.get("app_name")
    if not app_ref:
        return True, "I do not know which window you mean yet."

    if re.search(r"\b(schlie[sß]e?|beende?|mach)\b", text_l) and re.search(r"\b(zu|schlie[sß]|beende?|weg)\b", text_l):
        return True, f"schließe {app_ref}"

    if re.search(r"\b(zur[üu]ck|retour|wieder\s+zur[üu]ck)\b", text_l) and re.search(r"\b(verschieb|schieb|schiebe|beweg|bring|setz|mach)\b", text_l):
        return True, context.get("move_back_command") or "verschiebe aktives fenster zurück"

    placement = []
    monitor_match = re.search(r"\b(?:auf|an|zum|zu|in|auf\s+den|auf\s+dem)?\s*(?:den|dem|der)?\s*(linke[nm]?|linker|linkem|linken|rechte[nm]?|rechter|rechtem|rechten)\s+(?:monitor|bildschirm|screen)\b", text_l)
    if monitor_match:
        placement.append("auf linkem Monitor" if monitor_match.group(1).startswith("link") else "auf rechtem Monitor")

    desktop_match = re.search(r"\b(?:auf|an|zu|zur|in)?\s*(?:die|der)?\s*(?:arbeitsfläche|desktop|workspace|fläche)\s*(\d+)\b", text_l)
    if desktop_match:
        placement.append(f"auf Arbeitsfläche {desktop_match.group(1)}")

    placement_without_monitor = re.sub(
        r"\b(?:auf|an|zum|zu|in|auf\s+den|auf\s+dem)?\s*(?:den|dem|der)?\s*(linke[nm]?|linker|linkem|linken|rechte[nm]?|rechter|rechtem|rechten)\s+(?:monitor|bildschirm|screen)\b",
        "",
        text_l,
    )
    if re.search(r"\b(?:nach\s+)?(links|linke\s+seite)\b", placement_without_monitor):
        placement.append("links")
    elif re.search(r"\b(?:nach\s+)?(rechts|rechte\s+seite)\b", placement_without_monitor):
        placement.append("rechts")
    elif re.search(r"\b(vollbild|maximier(?:e|en)?|größer|groesser|full(?:screen)?)\b", text_l):
        placement.append("vollbild")

    if placement and re.search(r"\b(mach|verschieb|schieb|schiebe|beweg|bring|setz|pack|tu|auf)\b", text_l):
        return True, f"verschiebe aktives fenster {' '.join(placement)}"

    return False, ""
