"""Google Tasks (the "Aufgaben" you create in Google Calendar, Gmail or the Tasks app).

Listing needs the tasks or tasks.readonly scope; checking off needs the full tasks
scope. The Tasks API must also be enabled in the Google Cloud project.
"""
import re
import threading
import time
from datetime import date

import auth.google_calendar as gc

_CACHE_TTL = 30
_cache: dict = {"at": 0.0, "data": None}
_lock = threading.Lock()
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,200}$")


class TasksApiDisabled(RuntimeError):
    """The Google Tasks API is switched off in the user's Google Cloud project."""

    def __init__(self, enable_url: str):
        super().__init__("Google Tasks API disabled")
        self.enable_url = enable_url


def access() -> str:
    """"write", "read" or "none" depending on the granted OAuth scopes."""
    if not gc.is_authenticated():
        return "none"
    if gc.has_scope(gc.TASKS_SCOPE):
        return "write"
    if gc.has_scope(gc.TASKS_READONLY_SCOPE):
        return "read"
    return "none"


def _check_enabled(resp) -> None:
    if resp.status_code == 403 and ("has not been used" in resp.text or "disabled" in resp.text):
        m = re.search(r"https://console\.developers\.google\.com/apis/api/tasks\.googleapis\.com/overview\?project=\d+",
                      resp.text)
        raise TasksApiDisabled(m.group(0) if m else "https://console.cloud.google.com/apis/library/tasks.googleapis.com")


def invalidate() -> None:
    with _lock:
        _cache.update(at=0.0, data=None)


def list_open() -> list[dict] | None:
    """All open Google Tasks (with and without due date), due first. None = no access."""
    if access() == "none":
        return None
    with _lock:
        if _cache["data"] is not None and time.time() - _cache["at"] < _CACHE_TTL:
            return _cache["data"]
    lists = gc.request("GET", "/users/@me/lists", base=gc.TASKS_API_BASE, params={"maxResults": 20})
    _check_enabled(lists)
    lists.raise_for_status()
    today = date.today().isoformat()
    tasks = []
    for tl in lists.json().get("items", []):
        resp = gc.request("GET", f"/lists/{tl['id']}/tasks", base=gc.TASKS_API_BASE,
                          params={"showCompleted": "false", "showHidden": "false", "maxResults": 100})
        if not resp.ok:
            continue
        for t in resp.json().get("items", []):
            if t.get("status") == "completed" or not (t.get("title") or "").strip():
                continue
            due = (t.get("due") or "")[:10] or None   # Google keeps only the due *date*
            tasks.append({
                "id": t["id"],
                "list_id": tl["id"],
                "list": tl.get("title", ""),
                "title": t["title"].strip(),
                "due": due,
                "overdue": bool(due and due < today),
                "notes": (t.get("notes") or "")[:200],
            })
    tasks.sort(key=lambda t: (t["due"] is None, t["due"] or "", t["title"].lower()))
    with _lock:
        _cache.update(at=time.time(), data=tasks)
    return tasks


def set_completed(list_id: str, task_id: str, completed: bool) -> None:
    if not (_ID_RE.match(list_id or "") and _ID_RE.match(task_id or "")):
        raise ValueError("invalid task id")
    if access() != "write":
        raise PermissionError("reconnect needed for write access")
    body = {"status": "completed"} if completed else {"status": "needsAction", "completed": None}
    resp = gc.request("PATCH", f"/lists/{list_id}/tasks/{task_id}", base=gc.TASKS_API_BASE, json=body)
    _check_enabled(resp)
    resp.raise_for_status()
    invalidate()


def create(title: str, due: str | None = None, list_id: str = "@default") -> dict:
    """New task in the default list ("Meine Aufgaben"). due = YYYY-MM-DD (Google keeps only the date)."""
    if list_id != "@default" and not _ID_RE.match(list_id):
        raise ValueError("invalid list id")
    if access() != "write":
        raise PermissionError("reconnect needed for write access")
    body = {"title": title}
    if due:
        body["due"] = f"{due}T00:00:00.000Z"
    resp = gc.request("POST", f"/lists/{list_id}/tasks", base=gc.TASKS_API_BASE, json=body)
    _check_enabled(resp)
    resp.raise_for_status()
    invalidate()
    return resp.json()


def delete(list_id: str, task_id: str) -> None:
    if not (_ID_RE.match(list_id or "") and _ID_RE.match(task_id or "")):
        raise ValueError("invalid task id")
    if access() != "write":
        raise PermissionError("reconnect needed for write access")
    resp = gc.request("DELETE", f"/lists/{list_id}/tasks/{task_id}", base=gc.TASKS_API_BASE)
    _check_enabled(resp)
    if resp.status_code != 404:   # already gone = fine
        resp.raise_for_status()
    invalidate()
