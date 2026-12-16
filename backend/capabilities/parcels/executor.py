"""Parcel tracking from shipping e-mails (Amazon, DHL, Post AT, DPD, GLS, UPS, Hermes, other shops).

Carriers here have no free public tracking API, so the status comes from the
newest shipping mail per parcel. Each parcel links to the carrier's tracking
page (when a tracking number was found) and to the mail itself.

Scans the main inbox (MAIL_*) and, if set, a second parcel-only mailbox
(PARCEL_*); parcels from both are merged. Each parcel remembers its `account`
so the "Mail" link opens the message in the right mailbox.
"""
import email
import imaplib
import re
import threading
import time
from datetime import datetime, timedelta

from capabilities.mail import executor as mail

_CACHE_TTL = 600
_cache: dict = {"at": 0.0, "data": None}
_lock = threading.Lock()

# Sender search term -> carrier. Other shops are found via subject terms (_SUBJECT_SEARCHES).
CARRIERS = {
    "amazon": "Amazon", "dhl": "DHL", "post.at": "Post", "dpd": "DPD",
    "gls": "GLS", "ups.com": "UPS", "hermes": "Hermes",
}
# Candidates are picked locally from the subject (Gmail's IMAP SEARCH only matches whole words,
# so "Sendungsverfolgung" would miss "Sendungsverfolgungsnummer", and non-ASCII terms fail).
_CANDIDATE_SUBJECT = re.compile(
    r"versand|versend|verschickt|sendung|zustell|geliefert|paket|lieferung|bestell|abhol"
    r"|shipped|shipping|dispatched|delivery|delivered|ordered|order\b|tracking|package|parcel", re.IGNORECASE)
_MAX_HEADERS = 600            # newest mails whose headers are checked per mailbox
TRACKING_URLS = {
    "DHL": "https://www.dhl.de/de/privatkunden/pakete-empfangen/verfolgen.html?piececode={}",
    "Post": "https://www.post.at/s/sendungsdetails?snr={}",
    "DPD": "https://tracking.dpd.de/status/de_DE/parcel/{}",
    "GLS": "https://gls-group.com/AT/de/paketverfolgung?match={}",
    "UPS": "https://www.ups.com/track?tracknum={}",
    "Hermes": "https://www.myhermes.de/empfangen/sendungsverfolgung/sendungsinformation#{}",
}
# Ordered from final to early, first match wins. Used on the SUBJECT (decisive), see _status_for().
STATUSES = [
    ("delivered", "Zugestellt", r"zugestellt|geliefert|delivered|abgeholt|wurde\s+zugestellt"),
    ("pickup", "Zur Abholung", r"abholbereit|abholstation|zur\s+abholung|post\s*partner|ready\s+for\s+pickup|hinterlegt"),
    ("out", "In Zustellung", r"in\s+zustellung|heute\s+zugestellt|wird\s+heute|out\s+for\s+delivery|zustellfahrzeug"),
    ("delayed", "Verspätet", r"verspät|verzöger|delayed|delay\b"),
    ("shipped", "Unterwegs", r"versandt|verschickt|versendet|unterwegs|auf\s+dem\s+weg|shipped|dispatched|übergeben"
                             r"|in\s+transit|sendung\s+ist|versandbereit|sendungsverfolgung|sendungsnummer|tracking"),
    ("ordered", "Bestellt", r"bestellung|bestellt|ordered|order\s+confirm|bestätigung"),
]
# The body talks about the future ("will be delivered", "wird zugestellt") -> only past-tense delivery counts there.
_BODY_STATUSES = [
    ("delivered", "Zugestellt", r"wurde\s+(?:heute\s+)?zugestellt|ist\s+zugestellt|has\s+been\s+delivered|was\s+delivered"),
    ("pickup", "Zur Abholung", r"abholbereit|zur\s+abholung\s+bereit|ready\s+for\s+pickup|wurde\s+hinterlegt"),
    ("out", "In Zustellung", r"in\s+zustellung|out\s+for\s+delivery|zustellfahrzeug"),
    ("shipped", "Unterwegs", r"versandt|verschickt|unterwegs|auf\s+dem\s+weg|shipped|dispatched|in\s+transit"),
]
_SHIPPING_HINT = re.compile(
    r"versand|verschickt|zugestellt|zustellung|unterwegs|lieferung|geliefert|paket|sendung|abhol|bestellt|ordered"
    r"|shipped|dispatched|delivery|delivered|package|parcel|tracking", re.IGNORECASE)
# Same senders, but not a parcel: reviews, Subscribe & Save reminders, ads, invoices, payment.
_NOISE_SUBJECT = re.compile(
    r"review|bewert|expectations|zufrieden|reminder|erinnerung|subscribe|spar-?abo|it is time to|zeit,?\s+\w+\s+nach"
    r"|business|newsletter|angebot|deal|gutschein|coupon|rechnung|invoice|zahlung|payment|refund|erstattung"
    r"|regarding your (?:recent )?order|nachricht vo|message from|prime|kindle|audible|alexa|survey|umfrage"
    r"|subscription|abonnement|save \d|\d+\s?% |sale\b|discover|entdecke|steuer|tax\b|e-brief", re.IGNORECASE)
# Food / grocery delivery is not a parcel.
_FOOD_SENDERS = re.compile(r"foodora|lieferando|mjam|wolt|ubereats|uber\.com|gurkerl|billa|spar\.at|deliveroo", re.IGNORECASE)
_FUTURE = re.compile(r"\b(?:wird|werden|bald|voraussichtlich|will|soon|arriving|expected|estimated)\b", re.IGNORECASE)
_STATUS_PREFIX = re.compile(
    r"^\s*(?:ordered|dispatched|shipped|delivered|out for delivery|bestellt|versandt|zugestellt|geliefert"
    r"|wird heute zugestellt|unterwegs)\s*:\s*", re.IGNORECASE)
_TRACK_PARAM_RE = re.compile(
    r"(?:snr|piececode|idc|parcelNumber|parcelno|tracknum|tracknumbers|trackingNumber|match)=([A-Z0-9]{8,35})",
    re.IGNORECASE)
_TRACK_LABEL_RE = re.compile(
    r"(?:Sendungsnummer|Sendungs-?Nr\.?|Sendungsverfolgungsnummer|Tracking-?Nummer|Trackingnummer|Tracking\s+number"
    r"|Paketnummer|Paket-?Nr\.?)\s*:?\s*([A-Z0-9]{8,35})", re.IGNORECASE)
_AMAZON_ORDER_RE = re.compile(r"\b(\d{3}-\d{7}-\d{7})\b")
_SHOP_ORDER_RE = re.compile(r"(?:bestellung|order)\s*(?:nr\.?|nummer|number|#)?\s*:?\s*([A-Z]{0,4}\d{5,12})\b", re.IGNORECASE)
_CARRIER_IN_TEXT = [(re.compile(rf"\b{name}\b", re.IGNORECASE), name) for name in ("DHL", "DPD", "GLS", "UPS", "Hermes")] + [
    (re.compile(r"österreichische\s+post|post\.at|\bpost\s+ag\b", re.IGNORECASE), "Post")]
_MAX_FETCH = 300_000          # bytes per mail; text parts come first, attachments are skipped
_STALE_DAYS = 14              # no news for this long (and no delivery mail) -> assume it arrived


def _status(text: str, statuses=None) -> tuple[str, str]:
    for key, label, pattern in statuses or STATUSES:
        if re.search(pattern, text, re.IGNORECASE):
            return key, label
    return "unknown", "Info"


def _status_for(subject: str, body: str) -> tuple[str, str]:
    """The subject decides ("Dispatched: ..."); the body only if the subject says nothing."""
    key, label = _status(subject)
    if key == "delivered" and _FUTURE.search(subject):
        return "shipped", "Unterwegs"      # "Deine Bestellung wird bald geliefert"
    if key not in ("unknown", "ordered"):
        return key, label
    # "Ihre Bestellung ..." is the weakest hint: a clear final status in the body wins
    # (but not "out for delivery" etc. - order confirmations describe the whole process).
    body_key, body_label = _status(body[:3000], _BODY_STATUSES)
    if key == "ordered" and body_key not in ("delivered", "pickup"):
        return key, label
    return (body_key, body_label) if body_key != "unknown" else (key, label)


def _tracking_number(text: str) -> str | None:
    m = _TRACK_PARAM_RE.search(text) or _TRACK_LABEL_RE.search(text)
    return m.group(1).upper() if m else None


def _carrier(sender_addr: str, sender_name: str, body: str) -> str:
    addr = (sender_addr or "").lower()
    for term, carrier in CARRIERS.items():
        if term in addr:
            return carrier
    for pattern, carrier in _CARRIER_IN_TEXT:          # shop mail naming its carrier
        if pattern.search(body[:5000]):
            return carrier
    shop = re.sub(r"\s*[(<|].*$", "", sender_name or "").strip() or addr.split("@")[-1].split(".")[0].title()
    return shop[:24] or "Shop"


def _title(subject: str) -> str:
    """'Dispatched: ‘VETAIN Soja Crispies...’' -> 'VETAIN Soja Crispies...'."""
    title = _STATUS_PREFIX.sub("", subject).strip()
    return title.strip("‘’'\"„“ ") or subject


def _is_candidate(header: dict) -> bool:
    subject, addr = header["subject"], (header["from_addr"] or "").lower()
    if _NOISE_SUBJECT.search(subject) or _FOOD_SENDERS.search(addr):
        return False
    from_carrier = any(term in addr for term in CARRIERS)
    return bool(_CANDIDATE_SUBJECT.search(subject)) or (from_carrier and "amazon" not in addr)


def _scan(cfg: dict, days: int, account: str = "main") -> list[dict]:
    since = (datetime.now() - timedelta(days=days)).strftime("%d-%b-%Y")
    with mail._inbox(cfg) as imap:
        recent = mail._search(imap, "SINCE", since)[-_MAX_HEADERS:]
        # 1. headers only (cheap), pick candidates locally; 2. full text only for those.
        uids = [h["uid"].encode() for h in mail._headers_batch(imap, recent) if _is_candidate(h)][:80]
        if not uids:
            return []
        status, data = imap.uid("FETCH", b",".join(uids), f"(UID BODY.PEEK[]<0.{_MAX_FETCH}>)")
        if status != "OK":
            raise RuntimeError("IMAP fetch failed")

    messages = []
    for item in data:
        if not isinstance(item, tuple):
            continue
        m = re.search(rb"UID (\d+)", item[0])
        if not m:
            continue
        msg = email.message_from_bytes(item[1])
        subject = mail._decode(msg.get("Subject"))
        name, addr = mail._sender(msg.get("From"))
        plain, html = mail._bodies(msg)          # decoded (quoted-printable/base64), not the raw MIME source
        body = plain or mail._html_to_text(html)
        if _NOISE_SUBJECT.search(subject) or not _SHIPPING_HINT.search(subject + " " + body[:3000]):
            continue  # newsletters / deals / reviews from the same senders
        key, label = _status_for(subject, body)
        text = subject + " " + body[:5000]
        tracking = _tracking_number(html) or _tracking_number(body) or _tracking_number(subject)
        order = (_AMAZON_ORDER_RE.search(text) or _SHOP_ORDER_RE.search(text) or [None, None])[1]
        # Only the subject is reliable; a status found only in the body (ads mentioning "shipping")
        # needs an order or tracking number to count as a parcel.
        if _status(subject)[0] == "unknown" and not (tracking or order):
            continue
        messages.append({
            "uid": m.group(1).decode(),
            "account": account,
            "carrier": _carrier(addr, name, body),
            "subject": subject,
            "title": _title(subject),
            "date": mail._iso_date(msg.get("Date")),
            "status": key,
            "status_label": label,
            "tracking": tracking,
            "order": order,
        })
    return messages


def _group(messages: list[dict]) -> list[dict]:
    """One entry per parcel: tracking number > Amazon order > subject. Newest mail decides."""
    parcels: dict[str, dict] = {}
    alias: dict[str, str] = {}      # tracking AND order number point to the same parcel
    for msg in sorted(messages, key=lambda m: m["date"]):
        ids = [i for i in (msg["tracking"], msg["order"]) if i]
        key = next((alias[i] for i in ids if i in alias), None) or (ids[0] if ids else f"{msg['carrier']}:{msg['subject'][:40]}")
        for i in ids:
            alias[i] = key
        parcel = parcels.setdefault(key, {"history": []})
        parcel["history"].append({"date": msg["date"], "status": msg["status_label"], "subject": msg["subject"],
                                  "uid": msg["uid"], "account": msg.get("account", "main")})
        # Keep the product name from the first mail ("Ordered: ‘Clarks …’"); later ones may be generic.
        title = parcel.get("title") if parcel.get("title") and msg["status"] != "ordered" else msg.get("title", msg["subject"])
        parcel.update({
            "carrier": msg["carrier"], "title": title, "status": msg["status"],
            "status_label": msg["status_label"], "date": msg["date"], "mail_uid": msg["uid"],
            "mail_account": msg.get("account", "main"),
            "tracking": msg["tracking"] or parcel.get("tracking"),
        })
    result = []
    now = datetime.now().astimezone()
    cutoff = (now - timedelta(days=3)).isoformat()
    stale = (now - timedelta(days=_STALE_DAYS)).isoformat()
    for parcel in parcels.values():
        if parcel["status"] == "delivered" and parcel["date"] < cutoff:
            continue  # delivered parcels stay visible for 3 days
        if parcel["status"] != "delivered" and parcel["date"] < stale:
            continue  # shops (esp. Amazon) often send no delivery mail: no news for 2 weeks = arrived
        template = TRACKING_URLS.get(parcel["carrier"])
        parcel["tracking_url"] = template.format(parcel["tracking"]) if template and parcel["tracking"] else ""
        result.append(parcel)
    order = {"out": 0, "pickup": 1, "delayed": 2, "shipped": 3, "ordered": 4, "unknown": 5, "delivered": 6}
    return sorted(result, key=lambda p: (order.get(p["status"], 9), p["date"]), reverse=False)


def _same_login(a: dict, b: dict) -> bool:
    return a["host"].lower() == b["host"].lower() and a["user"].lower() == b["user"].lower()


def get_parcels(days: int = 21) -> dict:
    accounts = []
    for account in mail.ACCOUNTS:
        cfg = mail._config(account)
        if cfg and not any(_same_login(cfg, other) for _, other in accounts):
            accounts.append((account, cfg))
    if not accounts:
        return {"configured": False, "parcels": []}
    with _lock:
        if _cache["data"] and time.time() - _cache["at"] < _CACHE_TTL:
            return _cache["data"]
        messages, errors = [], []
        for account, cfg in accounts:
            try:
                messages += _scan(cfg, days, account)
            except (imaplib.IMAP4.error, OSError, RuntimeError) as exc:
                # IMAP errors only carry the server message, never the credentials.
                errors.append(f"{cfg['user']}: {str(exc)[:160]}")
        if len(errors) == len(accounts):
            return {"configured": True, "parcels": [], "error": "; ".join(errors)[:300]}
        data = {"configured": True, "parcels": _group(messages)}
        if errors:
            data["warning"] = "; ".join(errors)[:300]
            return data   # don't cache a partial result
        _cache.update(at=time.time(), data=data)
        return data
