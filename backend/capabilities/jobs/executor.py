"""Job application tracker: dashboard overview + voice answer ("Was gibt's Neues bei meinen Bewerbungen?")."""
import os
from datetime import datetime, timedelta

from capabilities.mail import executor as mail
from shared.i18n import lang

from . import classifier as c
from . import scanner, store

# Rejections / offers stay on the card this long, then only in the Großansicht.
CLOSED_VISIBLE_DAYS = 7
# Open applications without any news for this long count as "no answer" and leave the card.
STALE_DAYS = 45


def _follow_up_days() -> int:
    try:
        return max(3, int(os.environ.get("JOBS_FOLLOW_UP_DAYS", "14")))
    except ValueError:
        return 14


def _days_since(iso: str, now: datetime) -> int:
    try:
        return max(0, (now - datetime.fromisoformat(iso)).days)
    except (TypeError, ValueError):
        return 0


def get_overview(include_archived: bool = False) -> dict:
    """{configured, scanning, last_scan, error, follow_up_days, applications[], counts{}}. Starts a scan if due."""
    if mail._config() is None:
        return {"configured": False, "applications": [], "counts": {}}
    scanner.trigger()
    now = datetime.now().astimezone()
    follow_up = _follow_up_days()
    apps = store.list_applications(include_archived)
    for app in apps:
        quiet = _days_since(app["updated"], now)
        app["days_quiet"] = quiet
        waiting = app["status"] in ("applied", "received", "review")
        app["stale"] = waiting and quiet >= STALE_DAYS
        app["follow_up"] = waiting and follow_up <= quiet < STALE_DAYS
        app["visible"] = not app["archived"] and not app["stale"] and (
            app["status"] not in c.CLOSED or quiet <= CLOSED_VISIBLE_DAYS)
    counts = {
        "open": sum(1 for a in apps if not a["archived"] and not a["stale"] and a["status"] not in c.CLOSED),
        "stale": sum(1 for a in apps if not a["archived"] and a["stale"]),
        "interview": sum(1 for a in apps if not a["archived"] and a["status"] == "interview"),
        "rejected": sum(1 for a in apps if a["status"] == "rejected"),
        "total": len(apps),
    }
    return {"configured": True, **scanner.status(), "follow_up_days": follow_up, "applications": apps, "counts": counts}


# -- Voice ----------------------------------------------------------------------------------

_NEWS = ("interview", "offer", "rejected", "message")


def query_jobs(parsed: dict) -> dict:
    de = lang(parsed) == "de"
    data = get_overview()
    if not data["configured"]:
        return {"success": False, "message": "E-Mail ist nicht eingerichtet." if de else "E-mail is not set up."}
    now = datetime.now().astimezone()
    week_ago = (now - timedelta(days=7)).isoformat()
    news = [a for a in data["applications"] if a["status"] in _NEWS and a["updated"] >= week_ago]
    lines = []
    for a in news[:5]:
        who = a["company"]
        if a["status"] == "interview":
            lines.append(f"{who} hat dich zu einem Gespräch eingeladen." if de else f"{who} invited you to an interview.")
        elif a["status"] == "offer":
            lines.append(f"{who} hat dir eine Zusage geschickt!" if de else f"{who} sent you an offer!")
        elif a["status"] == "rejected":
            lines.append(f"{who} hat abgesagt." if de else f"{who} declined.")
        else:
            lines.append(f"{who} hat dir geschrieben." if de else f"{who} sent you a message.")
    open_count = data["counts"]["open"]
    follow = [a["company"] for a in data["applications"] if a["follow_up"]]
    if not lines:
        lines.append("Diese Woche gab es keine Rückmeldungen." if de else "No replies this week.")
    lines.append(f"{open_count} Bewerbungen sind noch offen." if de else f"{open_count} applications are still open.")
    if follow:
        names = ", ".join(follow[:3])
        lines.append(f"Schon länger keine Antwort: {names}." if de else f"No answer for a while: {names}.")
    return {"success": True, "message": " ".join(lines)}


def execute(parsed: dict) -> dict | None:
    if parsed.get("action") == "query_jobs":
        return query_jobs(parsed)
    return None
