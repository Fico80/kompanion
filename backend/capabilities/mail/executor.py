"""E-mail via IMAP: dashboard inbox, single-message view and voice commands.

Configure in .env:
    MAIL_IMAP_HOST=imap.gmail.com     # Gmail: needs an app password (2FA on)
    MAIL_IMAP_PORT=993
    MAIL_USER=you@example.com
    MAIL_PASSWORD=app-password
    MAIL_WEB_URL=https://mail.google.com   # optional, "open inbox" link

Reading always uses BODY.PEEK, so nothing is marked as read unless the user
explicitly asks for it (mark_read).
"""
import email
import imaplib
import os
import re
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from email.header import decode_header, make_header
from email.utils import parseaddr, parsedate_to_datetime
from html.parser import HTMLParser

from shared.i18n import lang

_CACHE_TTL = 60
_cache: dict = {"at": 0.0, "data": None}
_summary_cache: dict[str, str] = {}
_lock = threading.Lock()

_MAX_HTML = 400_000      # bytes of HTML sent to the browser viewer
_MAX_LLM_CHARS = 6000    # mail text handed to the LLM for a summary
_UID_RE = re.compile(r"^\d{1,12}$")


# -- Connection --------------------------------------------------------------

ACCOUNTS = ("main", "parcels")   # "parcels" = optional second mailbox, only scanned for shipping mails


def _config(account: str = "main") -> dict | None:
    """IMAP login for an account: MAIL_* (main inbox) or PARCEL_* (parcel-only mailbox)."""
    if account not in ACCOUNTS:
        raise ValueError("unknown mail account")
    prefix = "MAIL" if account == "main" else "PARCEL"
    host = os.environ.get(f"{prefix}_IMAP_HOST", "").strip()
    user = os.environ.get(f"{prefix}_USER", "").strip()
    password = os.environ.get(f"{prefix}_PASSWORD", "").strip()
    if not (host and user and password):
        return None
    try:
        port = int(os.environ.get(f"{prefix}_IMAP_PORT", "993"))
    except ValueError:
        port = 993
    web_url = os.environ.get(f"{prefix}_WEB_URL", "").strip()
    if not web_url and "gmail" in host:
        web_url = "https://mail.google.com"
    return {"host": host, "port": port, "user": user, "password": password, "web_url": web_url}


@contextmanager
def _inbox(cfg: dict, readonly: bool = True):
    imap = imaplib.IMAP4_SSL(cfg["host"], cfg["port"], timeout=15)
    try:
        imap.login(cfg["user"], cfg["password"])
        imap.select("INBOX", readonly=readonly)
        yield imap
    finally:
        try:
            imap.logout()
        except Exception:
            pass


def _search(imap, *criteria) -> list[bytes]:
    status, data = imap.uid("SEARCH", None, *criteria)
    if status != "OK":
        raise RuntimeError("IMAP search failed")
    return data[0].split()


# -- Parsing helpers ---------------------------------------------------------

def _decode(value: str | None) -> str:
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value))).strip()
    except Exception:
        return value.strip()


def _sender(value: str | None) -> tuple[str, str]:
    name, addr = parseaddr(_decode(value))
    return (name or addr), addr


def _iso_date(value: str | None) -> str:
    try:
        return parsedate_to_datetime(value).astimezone().isoformat(timespec="minutes")
    except Exception:
        return ""


def _headers(imap, uid: bytes) -> dict | None:
    status, parts = imap.uid("FETCH", uid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
    if status != "OK" or not parts or not isinstance(parts[0], tuple):
        return None
    msg = email.message_from_bytes(parts[0][1])
    name, addr = _sender(msg.get("From"))
    return {
        "uid": uid.decode(),
        "from": name,
        "from_addr": addr,
        "subject": _decode(msg.get("Subject")) or "(kein Betreff)",
        "date": _iso_date(msg.get("Date")),
    }


class _TextExtractor(HTMLParser):
    """HTML -> readable plain text (for summaries and the text fallback)."""
    _SKIP = {"script", "style", "head", "title"}
    _BREAK = {"br", "p", "div", "tr", "li", "h1", "h2", "h3", "h4", "table"}

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self._SKIP:
            self._skip += 1
        elif tag in self._BREAK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self._SKIP and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def _html_to_text(html: str) -> str:
    parser = _TextExtractor()
    try:
        parser.feed(html)
    except Exception:
        return re.sub(r"<[^>]+>", " ", html)
    text = "".join(parser.parts)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def _bodies(msg) -> tuple[str, str]:
    """(plain text, html) of the first text/plain and text/html parts."""
    plain, html = "", ""
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.get_content_maintype() == "multipart" or part.get("Content-Disposition", "").startswith("attachment"):
            continue
        ctype = part.get_content_type()
        if ctype not in ("text/plain", "text/html") or (ctype == "text/plain" and plain) or (ctype == "text/html" and html):
            continue
        payload = part.get_payload(decode=True) or b""
        charset = part.get_content_charset() or "utf-8"
        try:
            text = payload.decode(charset, errors="replace")
        except LookupError:
            text = payload.decode("utf-8", errors="replace")
        if ctype == "text/plain":
            plain = text
        else:
            html = text
    return plain.strip(), html


def _valid_uid(uid: str) -> bytes:
    if not _UID_RE.match(str(uid)):
        raise ValueError("invalid mail id")
    return str(uid).encode()


# -- Dashboard ---------------------------------------------------------------

_FETCH_UID_RE = re.compile(rb"UID (\d+)")


def _headers_batch(imap, uids: list[bytes]) -> list[dict]:
    """Headers of many messages in ONE fetch (instead of a round trip per mail), newest first."""
    if not uids:
        return []
    status, data = imap.uid("FETCH", b",".join(uids), "(UID BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
    if status != "OK":
        raise RuntimeError("IMAP fetch failed")
    by_uid = {}
    for item in data:
        if not isinstance(item, tuple):
            continue
        m = _FETCH_UID_RE.search(item[0])
        if not m:
            continue
        msg = email.message_from_bytes(item[1])
        name, addr = _sender(msg.get("From"))
        by_uid[m.group(1)] = {
            "uid": m.group(1).decode(),
            "from": name,
            "from_addr": addr,
            "subject": _decode(msg.get("Subject")) or "(kein Betreff)",
            "date": _iso_date(msg.get("Date")),
        }
    return [by_uid[u] for u in reversed(uids) if u in by_uid]


def _fetch_overview(cfg: dict, limit: int) -> dict:
    with _inbox(cfg) as imap:
        uids = _search(imap, "UNSEEN")
        today = _search(imap, "UNSEEN", "SINCE", datetime.now().strftime("%d-%b-%Y"))
        messages = _headers_batch(imap, uids[-limit:])
    return {"unread": len(uids), "unread_today": len(today), "messages": messages}


def invalidate_cache() -> None:
    with _lock:
        _cache.update(at=0.0, data=None)


def get_unread_mail(limit: int = 50) -> dict:
    """{configured, unread, unread_today, messages, web_url, error?}. Cached for 60 s."""
    cfg = _config()
    if cfg is None:
        return {"configured": False, "unread": 0, "unread_today": 0, "messages": [], "web_url": ""}
    with _lock:
        if _cache["data"] and time.time() - _cache["at"] < _CACHE_TTL:
            return _cache["data"]
        try:
            result = {"configured": True, "web_url": cfg["web_url"], **_fetch_overview(cfg, limit)}
        except (imaplib.IMAP4.error, OSError, RuntimeError) as exc:
            # IMAP errors only carry the server message, never the credentials.
            return {"configured": True, "unread": 0, "unread_today": 0, "messages": [],
                    "web_url": cfg["web_url"], "error": str(exc)[:200]}
        _cache.update(at=time.time(), data=result)
        return result


def get_message(uid: str, account: str = "main") -> dict | None:
    """Full message for the viewer. Stays unread (BODY.PEEK)."""
    cfg = _config(account)
    if cfg is None:
        return None
    uid_b = _valid_uid(uid)
    with _inbox(cfg) as imap:
        status, parts = imap.uid("FETCH", uid_b, "(FLAGS BODY.PEEK[])")
        if status != "OK" or not parts or not isinstance(parts[0], tuple):
            return None
        flags = parts[0][0].decode(errors="replace")
        msg = email.message_from_bytes(parts[0][1])
    plain, html = _bodies(msg)
    name, addr = _sender(msg.get("From"))
    return {
        "uid": uid_b.decode(),
        "account": account,
        "web_url": cfg["web_url"],
        "from": name,
        "from_addr": addr,
        "to": _decode(msg.get("To")),
        "subject": _decode(msg.get("Subject")) or "(kein Betreff)",
        "date": _iso_date(msg.get("Date")),
        "seen": "\\Seen" in flags,
        "text": plain or _html_to_text(html),
        "html": html[:_MAX_HTML] if html else "",
    }


def mark_read(uid: str, account: str = "main") -> bool:
    cfg = _config(account)
    if cfg is None:
        return False
    uid_b = _valid_uid(uid)
    with _inbox(cfg, readonly=False) as imap:
        status, _ = imap.uid("STORE", uid_b, "+FLAGS", "(\\Seen)")
    invalidate_cache()
    return status == "OK"


def mark_all_read() -> int:
    """Mark the unread snapshot of the main inbox as read, including mails beyond the dashboard limit."""
    cfg = _config()
    if cfg is None:
        raise RuntimeError("E-Mail ist nicht eingerichtet.")
    try:
        with _inbox(cfg, readonly=False) as imap:
            uids = _search(imap, "UNSEEN")
            for start in range(0, len(uids), 500):
                batch = b",".join(uids[start:start + 500])
                status, _ = imap.uid("STORE", batch, "+FLAGS.SILENT", "(\\Seen)")
                if status != "OK":
                    raise RuntimeError("IMAP konnte die Mails nicht als gelesen markieren.")
        return len(uids)
    finally:
        invalidate_cache()


def summarize(uid: str, response_lang: str = "de", account: str = "main") -> str | None:
    """Short LLM summary of one mail (local LLM by default). Cached per account+uid+lang."""
    key = f"{account}:{uid}:{response_lang}"
    if key in _summary_cache:
        return _summary_cache[key]
    message = get_message(uid, account)
    if message is None:
        return None
    from shared.llm import llm_complete

    body = message["text"][:_MAX_LLM_CHARS]
    if response_lang == "de":
        prompt = (
            "Fasse diese E-Mail auf Deutsch in 2-4 kurzen Sätzen zusammen. Nenne, worum es geht "
            "und ob etwas zu tun ist (Frist, Antwort, Termin). Antworte NUR mit der Zusammenfassung.\n\n"
            f"Von: {message['from']}\nBetreff: {message['subject']}\n\n{body}"
        )
    else:
        prompt = (
            "Summarize this e-mail in 2-4 short sentences. Say what it is about and whether any "
            "action is needed (deadline, reply, appointment). Reply ONLY with the summary.\n\n"
            f"From: {message['from']}\nSubject: {message['subject']}\n\n{body}"
        )
    summary = (llm_complete(prompt, max_tokens=220) or "").strip()
    if summary:
        _summary_cache[key] = summary
    return summary or None


# -- Voice commands ------------------------------------------------------------

def _find_uid(cfg: dict, sender: str | None) -> bytes | None:
    """Newest INBOX message, optionally from a sender (name or address part)."""
    with _inbox(cfg) as imap:
        if not sender:
            uids = _search(imap, "ALL")
            return uids[-1] if uids else None
        if sender.isascii():
            uids = _search(imap, "FROM", f'"{sender.replace(chr(34), "")}"')
            return uids[-1] if uids else None
        # Non-ASCII names (e.g. "Müller"): compare decoded senders of recent mail.
        needle = sender.lower()
        for uid in reversed(_search(imap, "ALL")[-300:]):
            h = _headers(imap, uid)
            if h and (needle in h["from"].lower() or needle in h["from_addr"].lower()):
                return uid
    return None


def _not_configured(response_lang: str) -> dict:
    msg = ("E-Mail ist nicht eingerichtet. Trag deinen IMAP-Zugang in den Einstellungen ein."
           if response_lang == "de" else "E-mail is not set up. Add your IMAP login in the settings.")
    return {"success": False, "message": msg}


def query_mail(parsed: dict) -> dict:
    response_lang = lang(parsed)
    cfg = _config()
    if cfg is None:
        return _not_configured(response_lang)
    try:
        with _inbox(cfg) as imap:
            unread = _search(imap, "UNSEEN")
            today = _search(imap, "UNSEEN", "SINCE", datetime.now().strftime("%d-%b-%Y"))
            newest = [h for h in (_headers(imap, u) for u in reversed(today[-3:])) if h]
    except (imaplib.IMAP4.error, OSError, RuntimeError) as exc:
        return {"success": False, "message": f"Mail-Fehler: {exc}" if response_lang == "de" else f"Mail error: {exc}"}

    if response_lang == "de":
        if not today:
            msg = "Heute sind keine neuen Mails gekommen."
        else:
            lines = [f"– {h['from']}: {h['subject']}" for h in newest]
            more = f" (die neuesten {len(newest)})" if len(today) > len(newest) else ""
            msg = f"Du hast heute {len(today)} neue Mail{'s' if len(today) != 1 else ''}{more}:\n" + "\n".join(lines)
        msg += f"\nInsgesamt {len(unread)} ungelesen."
    else:
        if not today:
            msg = "No new mail today."
        else:
            lines = [f"– {h['from']}: {h['subject']}" for h in newest]
            msg = f"You have {len(today)} new mail{'s' if len(today) != 1 else ''} today:\n" + "\n".join(lines)
        msg += f"\n{len(unread)} unread in total."
    return {"success": True, "message": msg}


def read_mail(parsed: dict) -> dict:
    response_lang = lang(parsed)
    cfg = _config()
    if cfg is None:
        return _not_configured(response_lang)
    sender = (parsed.get("mail_sender") or "").strip() or None
    try:
        uid = _find_uid(cfg, sender)
        if uid is None:
            msg = (f"Keine Mail von {sender} gefunden." if sender else "Keine Mail gefunden.") if response_lang == "de" \
                else (f"No mail from {sender} found." if sender else "No mail found.")
            return {"success": False, "message": msg}
        message = get_message(uid.decode())
        summary = summarize(uid.decode(), response_lang)
    except (imaplib.IMAP4.error, OSError, RuntimeError) as exc:
        return {"success": False, "message": f"Mail-Fehler: {exc}" if response_lang == "de" else f"Mail error: {exc}"}

    if not summary:
        summary = message["text"][:400] + ("…" if len(message["text"]) > 400 else "")
    head = (f"Mail von {message['from']}: „{message['subject']}“" if response_lang == "de"
            else f"Mail from {message['from']}: \"{message['subject']}\"")
    return {"success": True, "message": f"{head}\n{summary}", "mail_uid": message["uid"]}


def execute(parsed: dict) -> dict | None:
    action = parsed.get("action")
    if action == "query_mail":
        return query_mail(parsed)
    if action == "read_mail":
        return read_mail(parsed)
    return None
