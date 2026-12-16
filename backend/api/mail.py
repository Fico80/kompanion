"""Inbox, single messages and parcel tracking (all read-only unless marked read).

`account` is "main" (MAIL_*) or "parcels" (PARCEL_*, the optional parcel-only mailbox).
"""
from fastapi import APIRouter, HTTPException

from pydantic import BaseModel, Field

from capabilities.jobs import executor as jobs_exec
from capabilities.jobs import scanner as jobs_scanner
from capabilities.jobs import store as jobs_store
from capabilities.mail import executor as mail_exec
from capabilities.parcels import executor as parcels_exec

router = APIRouter(prefix="/api", tags=["mail"])


@router.get("/mail")
def mail_unread():
    return mail_exec.get_unread_mail()


@router.get("/parcels")
def parcels():
    return parcels_exec.get_parcels()


def _mail_call(fn, uid: str, account: str):
    try:
        return fn(uid, account)
    except ValueError:
        raise HTTPException(400, "invalid mail id")
    except Exception as exc:
        raise HTTPException(502, f"Mail-Fehler: {str(exc)[:200]}")


@router.get("/mail/{uid}")
def mail_message(uid: str, account: str = "main"):
    message = _mail_call(mail_exec.get_message, uid, account)
    if message is None:
        raise HTTPException(404, "mail not found")
    return message


@router.post("/mail/{uid}/read")
def mail_mark_read(uid: str, account: str = "main"):
    return {"ok": _mail_call(mail_exec.mark_read, uid, account)}


@router.post("/mail/read-all")
def mail_mark_all_read():
    try:
        return {"marked": mail_exec.mark_all_read()}
    except Exception as exc:
        raise HTTPException(502, f"Mail-Fehler: {str(exc)[:200]}") from exc


@router.post("/mail/{uid}/summary")
def mail_summary(uid: str, account: str = "main"):
    summary = _mail_call(lambda u, a: mail_exec.summarize(u, "de", a), uid, account)
    if summary is None:
        raise HTTPException(503, "Zusammenfassung nicht möglich (LLM nicht erreichbar?)")
    return {"summary": summary}


# -- Job applications (recognised from the main inbox) --------------------------------

class JobUpdate(BaseModel):
    status: str | None = Field(default=None, max_length=20)
    archived: bool | None = None
    company: str | None = Field(default=None, max_length=60)
    position: str | None = Field(default=None, max_length=120)


@router.get("/jobs")
def jobs_overview(archived: bool = False):
    return jobs_exec.get_overview(include_archived=archived)


@router.post("/jobs/scan")
def jobs_scan(rebuild: bool = False):
    """rebuild=true re-reads all application mails (manual corrections are kept)."""
    return {"started": jobs_scanner.trigger(force=True, rebuild=rebuild), **jobs_scanner.status()}


@router.patch("/jobs/{app_id}")
def jobs_update(app_id: int, req: JobUpdate):
    try:
        ok = jobs_store.update_application(app_id, **req.model_dump())
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if not ok:
        raise HTTPException(404, "application not found")
    return {"ok": True}


@router.delete("/jobs/{app_id}")
def jobs_delete(app_id: int):
    if not jobs_store.delete_application(app_id):
        raise HTTPException(404, "application not found")
    return {"ok": True}
