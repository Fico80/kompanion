"""Read-only information: weather, calendar agenda, public transport."""
from fastapi import APIRouter

from capabilities.calendar import executor as calendar_exec
from capabilities.transit import executor as transit_exec
from capabilities.weather import executor as weather_exec

router = APIRouter(prefix="/api", tags=["info"])


@router.get("/weather")
def weather_summary():
    try:
        return {"weather": weather_exec.get_weather_summary("de")}
    except Exception as exc:
        return {"weather": None, "error": str(exc)}


@router.get("/calendar")
def calendar_upcoming(days: int = 7):
    days = max(1, min(days, 31))
    try:
        events = calendar_exec.get_upcoming_events(days, limit=60)
    except Exception as exc:
        return {"connected": True, "events": [], "error": str(exc)[:200]}
    if events is None:
        return {"connected": False, "events": [], "auth_url": "/calendar/auth"}
    # Google Tasks are shown in the Aufgaben card (/api/tasks), not here.
    return {"connected": True, "events": events}


@router.get("/transit")
def transit_departures():
    return transit_exec.get_departures()
