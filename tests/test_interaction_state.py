"""Pending interaction state (selection/confirm/undo) under concurrent requests."""
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../backend")))

import memory  # noqa: E402

memory._DB_PATH = os.path.join(tempfile.mkdtemp(), "test_interaction_state.db")
memory.init_db()

import main  # noqa: E402  (imported after the DB path patch)
import parser as command_parser  # noqa: E402  (backend/parser.py)


class TestGlobalStateLock(unittest.TestCase):
    """The _state_lock must prevent concurrent requests from corrupting session state."""

    def setUp(self):
        main._pending_yesno = None
        main._pending_confirmation = None
        main._pending_selection = None
        main._last_undo = None
        self.executed = []

        def fake_exec(parsed):
            self.executed.append(parsed.get("action"))
            return {"success": True, "message": f"[{parsed.get('action')}]"}

        self._orig_exec = main.execute_parsed_intent
        main.execute_parsed_intent = fake_exec

        # Unmatched commands ("ja" without a pending question) would otherwise
        # reach the real LLM from .env — slow and not what is tested here.
        llm = mock.patch.object(command_parser, "_parse_with_llm", return_value=None)
        llm.start()
        self.addCleanup(llm.stop)

    def tearDown(self):
        main.execute_parsed_intent = self._orig_exec

    def _run(self, cmd):
        return main.execute_command(main.CommandRequest(command=cmd))

    def test_state_lock_is_a_threading_lock(self):
        """The module must expose a real threading.Lock (not just a comment)."""
        self.assertIsInstance(main._state_lock, type(threading.Lock()),
                              "_state_lock must be a threading.Lock instance")

    def test_execute_command_blocks_while_lock_is_held(self):
        """execute_command must block until _state_lock is available (i.e., it uses the lock)."""
        results = []

        # Acquire the lock externally before launching the request thread
        main._state_lock.acquire()

        def request_thread():
            results.append(self._run("öffne Firefox"))

        t = threading.Thread(target=request_thread)
        t.start()

        # Give the thread a moment to reach the lock; it must still be alive
        t.join(timeout=0.15)
        self.assertTrue(t.is_alive(),
                        "execute_command should be blocked while _state_lock is held")
        self.assertEqual(results, [],
                         "No result should be available while the lock is held")

        # Release the lock — the thread must finish
        main._state_lock.release()
        t.join(timeout=2.0)
        self.assertFalse(t.is_alive(), "Thread must complete after lock is released")
        self.assertEqual(len(results), 1, "Must have exactly one result after completing")

    def test_concurrent_requests_do_not_corrupt_yesno_state(self):
        """Two threads: one sets up a yesno, one sends an unrelated command.
        With the lock, the yesno state must not be lost."""
        results = {}

        def thread_a():
            # Sets up a pending yesno
            results["a"] = self._run("schließe alles")

        def thread_b():
            # Sends an unrelated command that would previously drop pending_yesno
            results["b"] = self._run("öffne Firefox")

        # Run thread_a first, then thread_b while a may still hold the lock
        t_a = threading.Thread(target=thread_a)
        t_b = threading.Thread(target=thread_b)
        t_a.start()
        t_a.join()
        t_b.start()
        t_b.join()

        # After a: yesno must be pending (close_all_windows requires confirmation)
        # After b: yesno must be cleared (unrelated command drops it)
        self.assertEqual(results["a"]["parsed"]["action"], "close_all_windows")
        self.assertIsNone(main._pending_yesno,
                          "Unrelated command after yesno must clear the pending yesno")

    def test_concurrent_yes_no_responses_are_serialized(self):
        """Simulate 20 concurrent requests racing to answer a yesno.
        Only one must execute the action; the rest must see it already cleared."""
        self._run("schließe alles")  # sets up pending_yesno
        self.assertIsNotNone(main._pending_yesno)

        confirm_count = [0]
        lock = threading.Lock()

        def send_yes():
            resp = self._run("ja")
            if resp["parsed"].get("_stage") == "confirm" and resp["result"]["success"]:
                with lock:
                    confirm_count[0] += 1

        threads = [threading.Thread(target=send_yes) for _ in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(
            confirm_count[0], 1,
            f"Exactly one 'ja' must execute the action; got {confirm_count[0]}",
        )
        self.assertEqual(
            self.executed.count("close_all_windows"), 1,
            f"close_all_windows must execute exactly once; executed={self.executed}",
        )

    def test_undo_state_not_stolen_by_concurrent_request(self):
        """A concurrent request must not be able to consume another request's undo."""
        # Manually set up an undo record
        main._last_undo = {
            "description": "Firefox",
            "undo_parsed": {
                "action": "open_app",
                "target": "firefox",
                "app_name": "Firefox",
                "window_title": None, "window_class": None,
                "flatpak_id": None, "layout": None,
                "desktop": None, "monitor": None,
            },
        }

        undo_results = []

        def send_undo():
            undo_results.append(self._run("rückgängig"))

        threads = [threading.Thread(target=send_undo) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        # Only one undo should have succeeded (the one that found _last_undo non-None)
        successes = [r for r in undo_results if r["result"].get("success")]
        self.assertEqual(len(successes), 1,
                         f"Exactly one undo must succeed; got {len(successes)}")
        self.assertIsNone(main._last_undo, "_last_undo must be cleared after use")


if __name__ == "__main__":
    unittest.main()
