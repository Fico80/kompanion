"""Google Tasks: listing, scopes, disabled API, checking off, combined numbering for voice."""
import os
import sys
import tempfile
import unittest
import warnings
from datetime import date, timedelta
from unittest import mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../backend")))

import auth.google_calendar as gc  # noqa: E402
import memory  # noqa: E402
from capabilities.tasks import executor as tasks_exec  # noqa: E402
from capabilities.tasks import google  # noqa: E402


class FakeResponse:
    def __init__(self, payload, status=200, text=""):
        self._payload = payload
        self.status_code = status
        self.ok = status < 400
        self.text = text

    def json(self):
        return self._payload

    def raise_for_status(self):
        if not self.ok:
            raise RuntimeError(f"HTTP {self.status_code}")


TODAY = date.today()
TASKS = [
    {"id": "t1", "title": "Steuer", "due": f"{TODAY + timedelta(days=1)}T00:00:00.000Z", "status": "needsAction"},
    {"id": "t2", "title": "Alt", "due": f"{TODAY - timedelta(days=2)}T00:00:00.000Z", "status": "needsAction"},
    {"id": "t3", "title": "Ohne Datum", "status": "needsAction"},
    {"id": "t4", "title": "Fertig", "status": "completed"},
    {"id": "t5", "title": "   ", "status": "needsAction"},
]


def fake_request(method, endpoint, base=gc.API_BASE, **kwargs):
    if endpoint == "/users/@me/lists":
        return FakeResponse({"items": [{"id": "L1", "title": "Meine Aufgaben"}]})
    if method == "GET":
        return FakeResponse({"items": TASKS})
    return FakeResponse({})   # PATCH


class GoogleTasksTests(unittest.TestCase):
    def setUp(self):
        google.invalidate()
        patches = [
            mock.patch.object(gc, "request", side_effect=fake_request),
            mock.patch.object(gc, "is_authenticated", return_value=True),
            mock.patch.object(gc, "has_scope", side_effect=lambda s: s == gc.TASKS_SCOPE),
        ]
        self.request = patches[0].start()
        for p in patches[1:]:
            p.start()
        for p in patches:
            self.addCleanup(p.stop)
        self.addCleanup(google.invalidate)

    def test_lists_all_open_tasks_due_first(self):
        tasks = google.list_open()
        self.assertEqual([t["title"] for t in tasks], ["Alt", "Steuer", "Ohne Datum"])
        self.assertTrue(tasks[0]["overdue"])
        self.assertIsNone(tasks[2]["due"])
        self.assertEqual(tasks[0]["list_id"], "L1")

    def test_check_off_patches_and_invalidates(self):
        google.list_open()
        google.set_completed("L1", "t1", True)
        patch = [c for c in self.request.call_args_list if c.args[0] == "PATCH"][0]
        self.assertEqual(patch.args[1], "/lists/L1/tasks/t1")
        self.assertEqual(patch.kwargs["json"], {"status": "completed"})
        self.assertIsNone(google._cache["data"])

    def test_invalid_ids_rejected(self):
        with self.assertRaises(ValueError):
            google.set_completed("L1", "../x", True)

    def test_read_only_scope_cannot_write(self):
        with mock.patch.object(gc, "has_scope", side_effect=lambda s: s == gc.TASKS_READONLY_SCOPE):
            self.assertEqual(google.access(), "read")
            self.assertEqual(len(google.list_open()), 3)
            with self.assertRaises(PermissionError):
                google.set_completed("L1", "t1", True)

    def test_no_scope_means_no_access(self):
        with mock.patch.object(gc, "has_scope", return_value=False):
            self.assertIsNone(google.list_open())

    def test_disabled_api_raises_with_enable_link(self):
        body = ("Google Tasks API has not been used in project 123 before or it is disabled. Enable it by visiting "
                "https://console.developers.google.com/apis/api/tasks.googleapis.com/overview?project=123 then retry.")
        with mock.patch.object(gc, "request", return_value=FakeResponse({}, 403, body)):
            with self.assertRaises(google.TasksApiDisabled) as ctx:
                google.list_open()
        self.assertTrue(ctx.exception.enable_url.endswith("project=123"))


class VoiceNumberingTests(unittest.TestCase):
    """'Aufgabe 2 erledigt' must hit the 2nd task as read out (local + Google mixed)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(memory, "_DB_PATH", os.path.join(self.tmp.name, "t.db"))
        p.start()
        self.addCleanup(p.stop)
        memory.init_db()
        memory.add_task("Milch kaufen", (TODAY + timedelta(days=3)).isoformat())
        self.google = [{"id": "g1", "list_id": "L1", "list": "x", "title": "Steuer", "due": TODAY.isoformat(),
                        "overdue": False, "notes": ""}]
        p2 = mock.patch.object(google, "list_open", return_value=self.google)
        p2.start()
        self.addCleanup(p2.stop)

    def test_query_lists_both_sorted_by_due(self):
        msg = tasks_exec.query_tasks("de")["message"]
        self.assertIn("1. Steuer", msg)
        self.assertIn("2. Milch kaufen", msg)

    def test_complete_by_index_uses_same_order(self):
        with mock.patch.object(google, "set_completed") as done:
            res = tasks_exec.complete_task({"lang": "de", "task_index": 1})
        done.assert_called_once_with("L1", "g1", True)
        self.assertIn("Steuer", res["message"])
        res = tasks_exec.complete_task({"lang": "de", "task_index": 2})
        self.assertIn("Milch kaufen", res["message"])
        self.assertEqual(memory.get_open_tasks(), [])

    def test_complete_google_without_write_access(self):
        with mock.patch.object(google, "set_completed", side_effect=PermissionError):
            res = tasks_exec.complete_task({"lang": "de", "task_ref": "steuer"})
        self.assertFalse(res["success"])
        self.assertIn("neu verbindest", res["message"])


class TasksEndpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            from fastapi.testclient import TestClient
        import main
        cls.client = TestClient(main.app, base_url="http://127.0.0.1:8000")

    def test_shape_and_disabled_hint(self):
        with mock.patch.object(google, "list_open",
                               side_effect=google.TasksApiDisabled("https://example/enable")):
            data = self.client.get("/api/tasks").json()
        self.assertEqual(set(data), {"tasks", "google"})
        self.assertEqual(data["google"]["enable_url"], "https://example/enable")

    def test_google_done_needs_write(self):
        with mock.patch.object(google, "set_completed", side_effect=PermissionError):
            self.assertEqual(self.client.post("/api/google-tasks/L1/t1/done").status_code, 403)
        with mock.patch.object(google, "set_completed", side_effect=ValueError):
            self.assertEqual(self.client.post("/api/google-tasks/L1/bad/done").status_code, 400)


if __name__ == "__main__":
    unittest.main()
