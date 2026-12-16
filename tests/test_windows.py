"""Window commands: KWin script plugin names."""
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../backend")))

import memory  # noqa: E402

memory._DB_PATH = os.path.join(tempfile.mkdtemp(), "test_windows.db")
memory.init_db()


class TestUniqueKWinPluginNames(unittest.TestCase):
    """close_app and close_all_windows must use unique plugin names to avoid D-Bus collisions."""

    def _captured_plugin_names(self, fn, *args, **kwargs):
        """Call fn(*args) with load_and_run_kwin_script mocked; return list of plugin names used."""
        import kwin_client
        names = []

        def fake_load(js, name):
            names.append(name)
            return True

        with patch.object(kwin_client, "load_and_run_kwin_script", side_effect=fake_load):
            fn(*args, **kwargs)

        return names

    def test_close_app_uses_unique_name_each_call(self):
        from capabilities.windows.executor import close_app
        names1 = self._captured_plugin_names(close_app, "firefox", "Firefox")
        names2 = self._captured_plugin_names(close_app, "firefox", "Firefox")
        self.assertEqual(len(names1), 1)
        self.assertEqual(len(names2), 1)
        self.assertNotEqual(names1[0], names2[0],
                            "Two consecutive close_app calls must use different plugin names")

    def test_close_all_windows_uses_unique_name_each_call(self):
        from capabilities.windows.executor import close_all_windows
        names1 = self._captured_plugin_names(close_all_windows)
        names2 = self._captured_plugin_names(close_all_windows)
        self.assertEqual(len(names1), 1)
        self.assertEqual(len(names2), 1)
        self.assertNotEqual(names1[0], names2[0],
                            "Two consecutive close_all_windows calls must use different plugin names")

    def test_close_app_plugin_name_contains_prefix(self):
        """Plugin names must still have a recognizable prefix for KWin debugging."""
        from capabilities.windows.executor import close_app
        names = self._captured_plugin_names(close_app, "code", "VS Code")
        self.assertTrue(names[0].startswith("kompanion_"),
                        f"Plugin name '{names[0]}' must start with 'kompanion_'")

    def test_close_all_plugin_name_contains_prefix(self):
        from capabilities.windows.executor import close_all_windows
        names = self._captured_plugin_names(close_all_windows)
        self.assertTrue(names[0].startswith("kompanion_"),
                        f"Plugin name '{names[0]}' must start with 'kompanion_'")

    def test_concurrent_calls_all_use_unique_names(self):
        """10 concurrent close_app calls must each use a distinct plugin name."""
        import threading

        import kwin_client
        from capabilities.windows.executor import close_app

        names = []
        lock = threading.Lock()

        def fake_load(js, name):
            with lock:
                names.append(name)
            return True

        def do_close():
            with patch.object(kwin_client, "load_and_run_kwin_script", side_effect=fake_load):
                close_app("firefox", "Firefox")

        threads = [threading.Thread(target=do_close) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(len(names), len(set(names)),
                         f"All 10 plugin names must be unique; got duplicates in {names}")


if __name__ == "__main__":
    unittest.main()
