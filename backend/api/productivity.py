"""Tasks, timers, focus, habits and the "Als Nächstes" summary."""
from datetime import date, datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import memory as mem
from capabilities.calendar import executor as calendar_exec
from capabilities.focus import executor as focus_exec
from capabilities.habits import store as habits_store
from capabilities.tasks import executor as tasks_exec
from capabilities.tasks import google as google_tasks
from capabilities.timer import executor as timer_exec

router = APIRouter(prefix="/api", tags=["productivity"])


class TaskRequest(BaseModel):
    text: str
    due: str | None = None   # YYYY-MM-DD


class FocusRequest(BaseModel):
    minutes: int | None = None


class HabitRequest(BaseModel):
    name: str
    icon: str = ""


class HabitCheck(BaseModel):
    done: bool
    day: str | None = None   # YYYY-MM-DD, default today


def _valid_day(value: str | None) -> str | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise HTTPException(400, "invalid date")


# -- Tasks (local + Google) -----------------------------------------------------

def _local_view(task: dict) -> dict:
    return {"source": "local", "id": task["id"], "text": task["text"], "due": task.get("due"),
            "due_label": tasks_exec._format_due(task.get("due"), "de")}


def _google_view(task: dict) -> dict:
    return {"source": "google", "id": task["id"], "list_id": task["list_id"], "list": task["list"],
            "text": task["title"], "due": task["due"], "due_label": tasks_exec._format_due(task["due"], "de")}


def _google_state() -> tuple[list[dict], dict]:
    """Google tasks + what the UI should say about access ("write"/"read"/"none", disabled API)."""
    state = {"access": google_tasks.access(), "enable_url": "", "reconnect_url": "/calendar/auth"}
    try:
        tasks = google_tasks.list_open() or []
    except google_tasks.TasksApiDisabled as exc:
        tasks, state["enable_url"] = [], exc.enable_url
    except Exception:
        tasks = []   # Google is a bonus; local tasks must always show
    return [_google_view(t) for t in tasks], state


def _all_tasks() -> dict:
    local = [_local_view(t) for t in mem.get_open_tasks()]
    google, state = _google_state()
    # Dated first (earliest first), then undated; local before Google on ties.
    combined = sorted(local + google, key=lambda t: (t["due"] is None, t["due"] or "", t["source"] != "local"))
    return {"tasks": combined, "google": state}


@router.get("/tasks")
def tasks_list():
    return _all_tasks()


@router.post("/tasks")
def tasks_add(req: TaskRequest):
    """Dashboard tasks go to Google Tasks; local list only as fallback (no access / Google down)."""
    text, due = req.text.strip()[:300], _valid_day(req.due)
    if not text:
        raise HTTPException(400, "empty task")
    notice = ""
    if google_tasks.access() == "write":
        try:
            google_tasks.create(text, due)
            return {**_all_tasks(), "saved_to": "google"}
        except Exception as exc:
            notice = f"Google Tasks nicht erreichbar ({str(exc)[:120]}) – lokal gespeichert."
    else:
        notice = "Keine Schreibrechte für Google Tasks – lokal gespeichert."
    mem.add_task(text, due)
    return {**_all_tasks(), "saved_to": "local", "notice": notice}


@router.post("/tasks/{task_id}/done")
def tasks_done(task_id: int):
    mem.complete_task(task_id)
    return _all_tasks()


@router.post("/tasks/{task_id}/reopen")
def tasks_reopen(task_id: int):
    mem.reopen_task(task_id)
    return _all_tasks()


@router.delete("/tasks/{task_id}")
def tasks_delete(task_id: int):
    mem.delete_task(task_id)
    return _all_tasks()


def _google_set(list_id: str, task_id: str, completed: bool | None) -> dict:
    """completed=None deletes the task."""
    try:
        if completed is None:
            google_tasks.delete(list_id, task_id)
        else:
            google_tasks.set_completed(list_id, task_id, completed)
    except ValueError:
        raise HTTPException(400, "invalid task id")
    except PermissionError:
        raise HTTPException(403, "Kalender neu verbinden (Schreibrecht für Google Tasks).")
    except Exception as exc:
        raise HTTPException(502, f"Google Tasks: {str(exc)[:200]}")
    return _all_tasks()


@router.post("/google-tasks/{list_id}/{task_id}/done")
def google_task_done(list_id: str, task_id: str):
    return _google_set(list_id, task_id, True)


@router.post("/google-tasks/{list_id}/{task_id}/reopen")
def google_task_reopen(list_id: str, task_id: str):
    return _google_set(list_id, task_id, False)


@router.delete("/google-tasks/{list_id}/{task_id}")
def google_task_delete(list_id: str, task_id: str):
    return _google_set(list_id, task_id, None)


# -- Timers & focus -------------------------------------------------------------

@router.get("/timers")
def timers_list():
    return timer_exec.list_timers()


@router.delete("/timers/{timer_id}")
def timers_cancel(timer_id: str):
    return {"ok": timer_exec.cancel_timer(timer_id), "timers": timer_exec.list_timers()}


@router.get("/focus")
def focus_status():
    return focus_exec.status()


@router.post("/focus/start")
def focus_start(req: FocusRequest):
    return focus_exec.start(req.minutes)


@router.post("/focus/stop")
def focus_stop():
    return focus_exec.stop()


# -- Habits ---------------------------------------------------------------------

@router.get("/habits")
def habits_list():
    return habits_store.list_habits()


@router.post("/habits")
def habits_add(req: HabitRequest):
    try:
        habits_store.add_habit(req.name, req.icon)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return habits_store.list_habits()


@router.delete("/habits/{habit_id}")
def habits_delete(habit_id: int):
    habits_store.archive_habit(habit_id)
    return habits_store.list_habits()


@router.post("/habits/{habit_id}/check")
def habits_check(habit_id: int, req: HabitCheck):
    habits_store.set_done(habit_id, req.done, _valid_day(req.day))
    return habits_store.list_habits()


# -- "Als Nächstes" --------------------------------------------------------------

@router.get("/upnext")
def up_next():
    """Next (or running) calendar event + the most urgent open tasks (local + Google)."""
    now = datetime.now().astimezone()
    event, calendar_connected = None, True
    try:
        events = calendar_exec.get_upcoming_events(days=7, limit=10)
        if events is None:
            calendar_connected = False
        else:
            timed = [e for e in events if not e["all_day"] and datetime.fromisoformat(e["end"]) > now]
            event = timed[0] if timed else (events[0] if events else None)
    except Exception:
        pass

    today = date.today().isoformat()
    tasks = _all_tasks()["tasks"]
    urgent = [t for t in tasks if t["due"] and t["due"] <= today]
    if not urgent:
        # Nothing due: suggest the oldest open task without a date.
        urgent = [t for t in tasks if not t["due"]][:1]
    return {"event": event, "tasks": urgent[:3], "calendar_connected": calendar_connected}
