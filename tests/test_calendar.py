"""Calendar: events from all selected calendars, ID quoting, Google Tasks permission."""
import os
import sys
import unittest
from datetime import datetime, timedelta
from unittest import mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../backend")))

import auth.google_calendar as gc  # noqa: E402
from capabilities.calendar import executor as cal  # noqa: E402


class FakeResponse:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status_code = status
        self.ok = status < 400

    def json(self):
        return self._payload

    def raise_for_status(self):
        if not self.ok:
            raise RuntimeError(f"HTTP {self.status_code}")


def _dt(days=0, hour=10):
    base = datetime.now().astimezone().replace(hour=hour, minute=0, second=0, microsecond=0)
    return (base + timedelta(days=days)).isoformat()


CAL_LIST = {"items": [
    {"id": "me@gmail.com", "summary": "me@gmail.com", "primary": True, "selected": True, "backgroundColor": "#9fe1e7"},
    {"id": "abc@group.calendar.google.com", "summary": "Bugs Bunny", "selected": True, "backgroundColor": "#f83a22"},
    {"id": "de.austrian#holiday@group.v.calendar.google.com", "summary": "Feiertage", "selected": True},
    {"id": "e_2_de#weeknum@group.v.calendar.google.com", "summary": "Kalenderwochen", "selected": True},
    {"id": "hidden@group.calendar.google.com", "summary": "Versteckt", "selected": False},
]}

EVENTS = {
    "me%40gmail.com": [{"summary": "Später", "start": {"dateTime": _dt(2, 15)}, "end": {"dateTime": _dt(2, 16)}}],
    "abc%40group.calendar.google.com": [{"summary": "zahnarzt", "start": {"dateTime": _dt(1, 13)}, "end": {"dateTime": _dt(1, 14)}}],
    "de.austrian%23holiday%40group.v.calendar.google.com": [{"summary": "Feiertag", "start": {"date": _dt(1)[:10]}, "end": {"date": _dt(2)[:10]}}],
}


def fake_request(method, endpoint, base=gc.API_BASE, **kwargs):
    if endpoint == "/users/me/calendarList":
        return FakeResponse(CAL_LIST)
    if endpoint.startswith("/calendars/"):
        cal_id = endpoint.split("/")[2]
        if cal_id not in EVENTS:
            return FakeResponse({"error": "not found"}, 404)
        return FakeResponse({"items": EVENTS[cal_id]})
    raise AssertionError(f"unexpected endpoint {endpoint}")


class CalendarTests(unittest.TestCase):
    def setUp(self):
        cal._calendar_cache.update(at=0.0, items=None)
        patches = [
            mock.patch.object(gc, "request", side_effect=fake_request),
            mock.patch.object(gc, "is_authenticated", return_value=True),
        ]
        self.request = patches[0].start()
        patches[1].start()
        for p in patches:
            self.addCleanup(p.stop)

    def test_selected_calendars_skip_hidden_and_week_numbers(self):
        names = [c["name"] for c in cal._selected_calendars()]
        self.assertEqual(names, ["me@gmail.com", "Bugs Bunny", "Feiertage"])

    def test_calendar_ids_are_url_quoted(self):
        cal.get_upcoming_events(7)
        endpoints = [c.args[1] for c in self.request.call_args_list]
        self.assertIn("/calendars/de.austrian%23holiday%40group.v.calendar.google.com/events", endpoints)

    def test_events_from_all_calendars_sorted(self):
        events = cal.get_upcoming_events(7)
        self.assertEqual([e["summary"] for e in events], ["Feiertag", "zahnarzt", "Später"])
        zahnarzt = events[1]
        self.assertEqual((zahnarzt["calendar"], zahnarzt["color"]), ("Bugs Bunny", "#f83a22"))
        self.assertTrue(events[0]["all_day"])

    def test_voice_query_uses_all_calendars(self):
        msg = cal.query_calendar("week", "de")["message"]
        self.assertIn("zahnarzt", msg)
        self.assertIn("Später", msg)


if __name__ == "__main__":
    unittest.main()
