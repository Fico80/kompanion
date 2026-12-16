import re

# "... auf Spotify" / "... on Spotify" only names the service and must not end
# up in the search query.
_SPOTIFY_SUFFIX_RE = re.compile(
    r"\s+(?:auf|bei|in|über|mit|on|with|via)\s+spotify\s*[.!?]*\s*$",
    re.IGNORECASE,
)


def _strip_spotify_suffix(text: str) -> str:
    return _SPOTIFY_SUFFIX_RE.sub("", text).rstrip(" .!?")


# "spiele die Musik wieder ab", "spiel weiter", "play music" name no song at all.
# They mean "resume playback" and belong to the audio stage (media_control play).
_GENERIC_PLAY_WORDS = {
    "die", "das", "den", "the", "mal", "bitte", "jetzt", "doch", "einfach", "please",
    "wieder", "weiter", "ab", "an", "again", "now", "some", "etwas", "it",
    "musik", "music", "lied", "song", "track", "wiedergabe", "playback",
}


def _is_generic_resume(text_lower: str) -> bool:
    m = re.search(r"\b(?:spiele?|play)\b(.*)", text_lower)
    if not m:
        return False
    words = re.findall(r"\w+", m.group(1))
    return all(word in _GENERIC_PLAY_WORDS for word in words)


def parse_spotify(text_lower: str, text_original: str) -> dict | None:
    text_lower = _strip_spotify_suffix(text_lower)
    text_original = _strip_spotify_suffix(text_original)

    def _result(action, target, query=None, label="Spotify"):
        return {
            "action": action,
            "target": target,
            "query": query,
            "app_name": label,
            "window_title": None,
            "window_class": None,
            "flatpak_id": None,
            "layout": None,
            "desktop": None,
            "monitor": None,
        }

    # "Was läuft gerade", "Was spielt gerade", "What's playing"
    if re.search(r"\b(was\s+(läuft|spielt|läuft\s+gerade|spielt\s+gerade)|welche[rns]?\s+song|aktuell(er)?\s+(song|track|lied)|was\s+höre\s+ich"
                 r"|what'?s\s+playing|what\s+song\s+is\s+this|current\s+song|now\s+playing)\b", text_lower):
        return _result("query_spotify", "current", label="Aktueller Song")

    # "Spiele Playlist Chill" / "Spiele die Playlist Chill" / "Play my playlist Deep Focus"
    playlist_re = r"\b(?:spiele?|öffne?|starte?|play|open|start)\s+(?:(?:die|meine|eine|the|my|a)\s+)?playlist\s+"
    m = re.search(playlist_re + r"(.+)", text_lower)
    if m:
        query = re.split(playlist_re, text_original, maxsplit=1, flags=re.IGNORECASE)[-1].strip()
        return _result("control_spotify", "search_playlist", query, "Playlist")

    # No song named, only "play/resume" → let the audio stage handle it.
    if _is_generic_resume(text_lower):
        return None

    # "Spiele Songs von [Artist]" / "Play music by [Artist]"
    m = re.search(r"\b(spiele?\s+(?:songs?\s+von|musik\s+von|etwas\s+von)|play\s+(?:songs?\s+by|music\s+by|something\s+by|anything\s+by))\s+(.+)", text_lower)
    if m:
        query = m.group(2).strip()
        return _result("control_spotify", "search_artist", query, f"Artist: {query}")

    # "Spiele von [Artist] [Song]" / "Play by [Artist] [Song]" — reversed word order
    m = re.search(r"\b(spiele?\s+von|play\s+by)\s+(\w+(?:\s+\w+)?)\s+(.+)", text_lower)
    if m:
        artist = m.group(2).strip()
        song = m.group(3).strip()
        query = f"track:{song} artist:{artist}"
        return _result("control_spotify", "search_track", query, f"♪ {song} — {artist}")

    # "Spiele [Song] von [Artist]" / "Play [Song] by [Artist]" — most precise
    m = re.search(r"\b(spiele?|play)\s+(?:(?:den|das|die|the)\s+)?(?:song|lied|track\s+)?(.+?)\s+(von|by)\s+(.+)", text_lower)
    if m:
        song = m.group(2).strip()
        artist = m.group(4).strip()
        query = f"track:{song} artist:{artist}"
        return _result("control_spotify", "search_track", query, f"♪ {song} — {artist}")

    # "Spiele den Song [name]" / "Play the song [name]"
    m = re.search(r"\b(spiele?|play)\s+(?:(?:den|das|die|the)\s+)?(?:song|lied|track)\s+(.+)", text_lower)
    if m:
        query = m.group(2).strip()
        return _result("control_spotify", "search_track", query, f"Song: {query}")

    # "Spiele [Songname]" / "Play [Songname]" — catch-all
    m = re.search(r"\b(spiele?|play)\s+(.+)", text_lower)
    if m:
        query = m.group(2).strip()
        return _result("control_spotify", "search_track", query, f"Song: {query}")

    return None
