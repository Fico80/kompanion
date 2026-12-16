"""Dashboard backend: tiles storage, note file access, timer registry, endpoints."""
import os
import sys
import tempfile
import time
import unittest
import warnings
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../backend")))

from capabilities.notes import executor as notes_exec  # noqa: E402
from capabilities.timer import executor as timer_exec  # noqa: E402
from shared import tiles as tiles_store  # noqa: E402


class TilesStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        patcher = mock.patch.object(tiles_store, "TILES_FILE", os.path.join(self.tmp.name, "tiles.json"))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_missing_file_is_empty(self):
        self.assertEqual(tiles_store.load_tiles(), [])

    def test_roundtrip_keeps_order_and_fills_title(self):
        saved = tiles_store.save_tiles([
            {"title": "Work", "command": "open Firefox left"},
            {"command": "open KeePassXC"},
        ])
        self.assertEqual([t["title"] for t in saved], ["Work", "open KeePassXC"])
        self.assertEqual(tiles_store.load_tiles(), saved)

    def test_invalid_entries_are_dropped_and_lengths_capped(self):
        saved = tiles_store.save_tiles([
            {"title": "no command", "command": "  "},
            "not a dict",
            {"title": "x" * 500, "command": "c" * 1000, "extra": "ignored"},
        ])
        self.assertEqual(len(saved), 1)
        self.assertEqual(len(saved[0]["title"]), 60)
        self.assertEqual(len(saved[0]["command"]), 300)
        self.assertNotIn("extra", saved[0])

    def test_non_list_is_rejected(self):
        with self.assertRaises(ValueError):
            tiles_store.save_tiles({"title": "x", "command": "y"})


class NoteFilesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        notes = Path(self.tmp.name) / "Notes"
        notes.mkdir()
        (notes / "2026-01-01_einkauf.md").write_text("# 2026-01-01 10:00\n\n### Einkauf\n\n- Milch\n- Brot\n", encoding="utf-8")
        (notes / "2026-02-01_ideen.md").write_text("# 2026-02-01 09:00\n\nVision Modul bauen\n", encoding="utf-8")
        (notes / ".hidden.md").write_text("secret", encoding="utf-8")
        (notes / "other.txt").write_text("not a note", encoding="utf-8")
        (Path(self.tmp.name) / "outside.md").write_text("outside", encoding="utf-8")
        patcher = mock.patch.object(notes_exec, "NOTES_DIR", notes)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_list_only_visible_markdown_with_titles(self):
        notes = notes_exec.list_note_files()
        self.assertEqual({n["name"] for n in notes}, {"2026-01-01_einkauf.md", "2026-02-01_ideen.md"})
        titles = {n["name"]: n["title"] for n in notes}
        self.assertEqual(titles["2026-01-01_einkauf.md"], "Einkauf")
        # No heading besides the timestamp: fall back to the file name.
        self.assertEqual(titles["2026-02-01_ideen.md"], "2026-02-01_ideen")

    def test_search(self):
        self.assertEqual([n["name"] for n in notes_exec.list_note_files("milch")], ["2026-01-01_einkauf.md"])
        self.assertEqual(notes_exec.list_note_files("gibtsnicht"), [])

    def test_read_rejects_paths_and_hidden_files(self):
        self.assertIsNotNone(notes_exec.read_note_file("2026-01-01_einkauf.md"))
        for name in ["../outside.md", "/etc/passwd", ".hidden.md", "other.txt", "", "missing.md"]:
            with self.subTest(name=name):
                self.assertIsNone(notes_exec.read_note_file(name))


class TimerRegistryTests(unittest.TestCase):
    def test_list_and_cancel(self):
        with mock.patch.object(timer_exec.subprocess, "run"):
            timer_exec.set_timer(600, "Pizza", "de")
            timers = [t for t in timer_exec.list_timers() if t["label"] == "Pizza"]
            self.assertEqual(len(timers), 1)
            self.assertAlmostEqual(timers[0]["remaining"], 600, delta=2)
            self.assertTrue(timer_exec.cancel_timer(timers[0]["id"]))
            self.assertFalse(timer_exec.cancel_timer(timers[0]["id"]))
            self.assertFalse(any(t["label"] == "Pizza" for t in timer_exec.list_timers()))

    def test_fired_timer_is_removed(self):
        with mock.patch.object(timer_exec.subprocess, "run"):
            timer_exec.set_timer(0, "now", "en")
            time.sleep(0.3)
            self.assertFalse(any(t["label"] == "now" for t in timer_exec.list_timers()))


class DashboardEndpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            from fastapi.testclient import TestClient
        import main
        cls.client = TestClient(main.app, base_url="http://127.0.0.1:8000")

    def test_media_rejects_unknown_action(self):
        self.assertEqual(self.client.post("/api/media/rm").status_code, 400)

    def test_brightness_rejects_bad_monitor(self):
        self.assertEqual(self.client.post("/api/brightness", json={"value": 50, "monitor": 5}).status_code, 400)

    def test_empty_task_rejected(self):
        self.assertEqual(self.client.post("/api/tasks", json={"text": "   "}).status_code, 400)

    def test_note_traversal_is_404(self):
        self.assertEqual(self.client.get("/api/notes/..%2F.env").status_code, 404)
        self.assertEqual(self.client.get("/api/notes/.env").status_code, 404)

    def test_tiles_put_requires_list(self):
        self.assertEqual(self.client.put("/api/tiles", json={"a": 1}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
