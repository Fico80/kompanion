"""Scan the main inbox for application mails (read-only, mails stay unread).

Runs in a background thread, at most every SCAN_INTERVAL seconds, triggered by the
dashboard (GET /api/jobs) or explicitly (POST /api/jobs/scan). Each mail is processed
once (Message-ID stored in job_mails). First run looks back FIRST_SCAN_DAYS days.

When classifier.RULES_VERSION changes (or on request), everything is re-read from the
oldest known application mail on and manual corrections are re-applied (rebuild).
"""
import email
import imaplib
import logging
import re
import threading
import time
from datetime import datetime, timedelta

from capabilities.mail import executor as mail
from shared.llm import llm_complete

from . import classifier as c
from . import store

log = logging.getLogger(__name__)

SCAN_INTERVAL = 600
FIRST_SCAN_DAYS = 120
# Mails that need the LLM while it is unreachable (e.g. Gaming mode) wait this long for it,
# then they are stored with the rule-based fallback.
LLM_WAIT_DAYS = 7
_MAX_FETCH = 300_000            # bytes per mail: enough for the text parts, skips big attachments
# IMAP SEARCH terms (OR-ed by running one search each). Classification filters the noise afterwards.
_SEARCHES = [
    ("FROM", "jobs-noreply@linkedin.com"),
    ("FROM", "hokify"),
    ("SUBJECT", "Bewerbung"),
    ("SUBJECT", "application"),
    ("SUBJECT", "applying"),
    ("SUBJECT", "interview"),
    ("SUBJECT", "Einladung"),
    ("SUBJECT", "Termin"),
]

_state = {"running": False, "last_run": 0.0, "error": None}
_state_lock = threading.Lock()


def status() -> dict:
    return {"scanning": _state["running"], "last_scan": store.get_meta("last_scan"), "error": _state["error"]}


def _rules_outdated() -> bool:
    return store.get_meta("rules_version") != str(c.RULES_VERSION)


def trigger(force: bool = False, rebuild: bool = False) -> bool:
    """Start a background scan if due (or forced). Returns True if a scan was started.

    rebuild=True (or changed recognition rules) re-reads all application mails.
    """
    if mail._config() is None:
        return False
    rebuild = rebuild or _rules_outdated()
    with _state_lock:
        if _state["running"] or (not (force or rebuild) and time.time() - _state["last_run"] < SCAN_INTERVAL):
            return False
        _state.update(running=True, last_run=time.time())
    threading.Thread(target=_run, args=(rebuild,), name="job-scan", daemon=True).start()
    return True


def rebuild() -> int:
    """Re-read all application mails with the current rules; manual corrections are kept."""
    oldest = store.reset_for_rebuild()
    since = None
    if oldest:
        try:
            since = datetime.fromisoformat(oldest).replace(tzinfo=None) - timedelta(days=1)
        except ValueError:
            since = None
    count = scan(since=since)
    applied = store.apply_overrides()
    store.set_meta("rules_version", str(c.RULES_VERSION))
    log.info("[JOBS] rebuild: %d Mails neu eingelesen, %d Korrekturen übernommen", count, applied)
    return count


def _run(full: bool = False) -> None:
    try:
        count = rebuild() if full else scan()
        _state["error"] = None
        if count:
            log.info("[JOBS] %d neue Bewerbungsmails", count)
    except (imaplib.IMAP4.error, OSError, RuntimeError) as exc:
        # IMAP errors only carry the server message, never the credentials.
        _state["error"] = str(exc)[:200]
        log.warning("[JOBS] scan failed: %s", exc)
    except Exception as exc:   # background thread: never die silently
        _state["error"] = f"Interner Fehler: {type(exc).__name__}"
        log.exception("[JOBS] scan crashed")
    finally:
        _state["running"] = False


def _since(start: datetime | None = None) -> str:
    if start is not None:
        return min(start, datetime.now() - timedelta(days=FIRST_SCAN_DAYS)).strftime("%d-%b-%Y")
    last = store.get_meta("last_scan")
    retry = store.get_meta("retry_from")     # oldest mail postponed because the LLM was unreachable
    try:
        start = datetime.fromisoformat(last) - timedelta(days=2) if last else None
        if start and retry:
            start = min(start, datetime.fromisoformat(retry).replace(tzinfo=None) - timedelta(days=1))
    except ValueError:
        start = None
    start = start or datetime.now() - timedelta(days=FIRST_SCAN_DAYS)
    return start.strftime("%d-%b-%Y")


def _fetch(imap, uids: list[bytes]) -> list[tuple[bytes, email.message.Message]]:
    result = []
    for i in range(0, len(uids), 50):
        chunk = uids[i:i + 50]
        status, data = imap.uid("FETCH", b",".join(chunk), f"(UID BODY.PEEK[]<0.{_MAX_FETCH}>)")
        if status != "OK":
            raise RuntimeError("IMAP fetch failed")
        for item in data:
            if isinstance(item, tuple):
                m = re.search(rb"UID (\d+)", item[0])
                if m:
                    result.append((m.group(1), email.message_from_bytes(item[1])))
    return result


def _message_ids(imap, uids: list[bytes]) -> dict[bytes, str]:
    """UID -> Message-ID with a cheap header-only fetch (to skip already processed mails)."""
    ids = {}
    for i in range(0, len(uids), 200):
        chunk = uids[i:i + 200]
        status, data = imap.uid("FETCH", b",".join(chunk), "(UID BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])")
        if status != "OK":
            raise RuntimeError("IMAP fetch failed")
        for item in data:
            if isinstance(item, tuple):
                m = re.search(rb"UID (\d+)", item[0])
                if m:
                    header = email.message_from_bytes(item[1])
                    ids[m.group(1)] = (header.get("Message-ID") or "").strip() or f"uid:{m.group(1).decode()}"
    return ids


def _resolve(info: dict, subject: str, sender: str, body: str, date: str = "") -> dict | None:
    """Fill status/company the rules couldn't determine (LLM), with safe fallbacks.

    Returns None = postpone: the LLM is unreachable (Gaming mode, server down) and the mail is
    recent, so it is retried on a later scan instead of being stored with a guess forever.
    """
    if info["status"] is None or not info["company"]:
        raw = llm_complete(c.llm_prompt(subject, sender, body), max_tokens=120)
        if raw is None and _recent(date):
            return None
        answer = c.parse_llm_answer(raw)
        if answer:
            if info["status"] is None:
                info["status"] = answer["status"]
            if not info["company"] and answer["company"]:
                info.update(company=answer["company"], company_from="subject")
            if not info["position"]:
                info["position"] = answer["position"]
    if info["status"] is None:
        # No rule and no LLM verdict: most unclassified application mails are receipts / updates.
        info["status"] = "received"
    return info


def _recent(date: str) -> bool:
    try:
        return datetime.now().astimezone() - datetime.fromisoformat(date) < timedelta(days=LLM_WAIT_DAYS)
    except (TypeError, ValueError):
        return False


def scan(since: datetime | None = None) -> int:
    """Process new application mails (from `since` on, else since the last scan). Returns how many were recorded."""
    cfg = mail._config()
    if cfg is None:
        return 0
    if store.get_meta("rules_version") is None and store.get_meta("last_scan") is None:
        store.set_meta("rules_version", str(c.RULES_VERSION))   # very first scan already uses the current rules
    started = datetime.now()
    since = _since(since)
    with mail._inbox(cfg) as imap:
        uids: set[bytes] = set()
        for criteria in _SEARCHES:
            uids |= set(mail._search(imap, "SINCE", since, *criteria))
        ordered = sorted(uids, key=int)
        ids = _message_ids(imap, ordered)
        known = store.known_message_ids(list(ids.values()))
        new = [u for u in ordered if ids.get(u) not in known]
        messages = _fetch(imap, new) if new else []

    candidates = []
    for uid, msg in messages:
        name, addr = mail._sender(msg.get("From"))
        subject = mail._decode(msg.get("Subject"))
        plain, html = mail._bodies(msg)
        body = plain or mail._html_to_text(html)
        message_id = ids.get(uid) or f"uid:{uid.decode()}"
        info = c.classify(subject, name, addr, body)
        if info is None:
            store.mark_ignored(message_id)
            continue
        candidates.append((mail._iso_date(msg.get("Date")), uid, message_id, name, addr, subject, body, info))

    recorded = 0
    postponed = []
    for date, uid, message_id, name, addr, subject, body, info in sorted(candidates, key=lambda x: x[0]):
        info = _resolve(info, subject, f"{name} <{addr}>", body, date)
        if info is None:
            postponed.append(date)
            log.info('[JOBS] "%s" → später (LLM nicht erreichbar)', subject[:80])
            continue
        store.record_mail({"message_id": message_id, "account": "main", "uid": uid.decode(), "date": date,
                           "subject": subject, "sender": name, "sender_addr": addr}, info)
        log.info('[JOBS] "%s" → %s (%s)', subject[:80], info["status"], info.get("company") or "?")
        recorded += 1
    store.set_meta("last_scan", started.isoformat(timespec="seconds"))
    store.set_meta("retry_from", min(postponed) if postponed else "")
    return recorded
