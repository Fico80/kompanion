"""Config files (apps/urls/shortcuts): mtime cache and atomic writes."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../backend")))

import memory  # noqa: E402

memory._DB_PATH = os.path.join(tempfile.mkdtemp(), "test_config_files.db")
memory.init_db()


class TestConfigFileCaching(unittest.TestCase):
    """_load_apps and _load_urls must read from disk only when the file has changed."""

    def _make_json_file(self, data: dict) -> str:
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w") as f:
            json.dump(data, f)
        return path

    def _reset_cache(self):
        import shared.config as cfg
        cfg._apps_cache = None
        cfg._apps_mtime = 0.0
        cfg._urls_cache = None
        cfg._urls_mtime = 0.0

    def setUp(self):
        self._reset_cache()

    def tearDown(self):
        # Must also clean up after the last test so subsequent test files see a clean slate
        self._reset_cache()

    def test_load_apps_reads_file_on_first_call(self):
        import shared.config as cfg
        path = self._make_json_file({"firefox": {"cmd": "firefox"}})
        with patch.object(cfg, "APPS_FILE", path):
            result = cfg._load_apps()
        self.assertIn("firefox", result)

    def test_load_apps_normalizes_alias_keys_to_lowercase(self):
        import shared.config as cfg
        path = self._make_json_file({"Anti Gravity": {"cmd": "antigravity", "name": "Antigravity"}})
        with patch.object(cfg, "APPS_FILE", path):
            result = cfg._load_apps()
        self.assertIn("anti gravity", result)
        self.assertNotIn("Anti Gravity", result)
        self.assertEqual(result["anti gravity"]["name"], "Antigravity")

    def test_load_apps_returns_cached_on_repeated_call(self):
        """Second call with no file change must not re-open the file."""
        import shared.config as cfg
        path = self._make_json_file({"firefox": {"cmd": "firefox"}})
        open_calls = []
        real_open = open

        def counting_open(p, *args, **kwargs):
            if p == path:
                open_calls.append(p)
            return real_open(p, *args, **kwargs)

        with patch.object(cfg, "APPS_FILE", path), \
             patch("builtins.open", side_effect=counting_open):
            cfg._load_apps()  # first call → reads file
            cfg._load_apps()  # second call → should use cache

        self.assertEqual(len(open_calls), 1,
                         "File must be read only once when mtime hasn't changed")

    def test_load_apps_invalidates_cache_when_file_changes(self):
        """Cache must be invalidated when the file's mtime changes."""
        import shared.config as cfg
        path = self._make_json_file({"firefox": {"cmd": "firefox"}})
        with patch.object(cfg, "APPS_FILE", path):
            result1 = cfg._load_apps()
            self.assertIn("firefox", result1)

            # Overwrite the file — ensure mtime differs (sleep 1ms + utime trick)
            time.sleep(0.01)
            new_data = {"vscode": {"cmd": "code"}}
            with open(path, "w") as f:
                json.dump(new_data, f)
            # Touch to ensure mtime is definitely different
            os.utime(path, None)

            result2 = cfg._load_apps()

        self.assertNotIn("firefox", result2)
        self.assertIn("vscode", result2, "Cache must refresh after file changes")

    def test_load_urls_cached(self):
        import shared.config as cfg
        path = self._make_json_file({"google": {"url": "https://google.com"}})
        open_calls = []
        real_open = open

        def counting_open(p, *args, **kwargs):
            if p == path:
                open_calls.append(p)
            return real_open(p, *args, **kwargs)

        with patch.object(cfg, "URLS_FILE", path), \
             patch("builtins.open", side_effect=counting_open):
            cfg._load_urls()
            cfg._load_urls()

        self.assertEqual(len(open_calls), 1, "URLs file must be read only once per mtime epoch")

    def test_load_urls_normalizes_alias_keys_to_lowercase(self):
        import shared.config as cfg
        path = self._make_json_file({"GoStudent": {"url": "https://example.com", "title": "GoStudent"}})
        with patch.object(cfg, "URLS_FILE", path):
            result = cfg._load_urls()
        self.assertIn("gostudent", result)
        self.assertNotIn("GoStudent", result)
        self.assertEqual(result["gostudent"]["title"], "GoStudent")

    def test_load_apps_returns_stale_cache_on_read_error(self):
        """If the file is temporarily unreadable, the last known cache must be returned."""
        import shared.config as cfg
        path = self._make_json_file({"firefox": {"cmd": "firefox"}})
        with patch.object(cfg, "APPS_FILE", path):
            cfg._load_apps()  # populate cache

        # Now make the file unreadable (simulate error)
        with patch.object(cfg, "APPS_FILE", "/nonexistent/apps.json"):
            result = cfg._load_apps()

        self.assertIn("firefox", result, "Stale cache must be returned on read error")


class TestAtomicConfigWrites(unittest.TestCase):
    """urls.json and shortcuts.json must never be left half-written after a crash."""

    def _write_json(self, path: str, data: dict) -> None:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    # --- helpers ---

    def _make_urls_file(self) -> str:
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "urls.json")
        self._write_json(path, {"existing": {"url": "https://example.com", "title": "Example"}})
        return path

    def _make_shortcuts_file(self) -> str:
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "shortcuts.json")
        self._write_json(path, {"work": ["öffne Firefox", "öffne VS Code"]})
        return path

    # --- save_url ---

    def test_save_url_produces_valid_json(self):
        from capabilities.shortcuts import executor as ex
        urls_path = self._make_urls_file()
        parsed = {"target": "github", "url": "https://github.com", "url_title": "GitHub"}
        with patch.object(ex, "URLS_FILE", urls_path):
            result = ex.save_url(parsed, response_lang="en")
        self.assertTrue(result["success"])
        with open(urls_path, encoding="utf-8") as f:
            data = json.load(f)
        self.assertIn("github", data)
        self.assertEqual(data["github"]["url"], "https://github.com")

    def test_save_url_no_tmp_file_left_behind(self):
        from capabilities.shortcuts import executor as ex
        urls_path = self._make_urls_file()
        parsed = {"target": "github", "url": "https://github.com", "url_title": "GitHub"}
        with patch.object(ex, "URLS_FILE", urls_path):
            ex.save_url(parsed, response_lang="en")
        dir_ = os.path.dirname(urls_path)
        tmp_files = [f for f in os.listdir(dir_) if f.endswith(".tmp")]
        self.assertEqual(tmp_files, [], f"Temp files left behind: {tmp_files}")

    def test_delete_url_produces_valid_json(self):
        from capabilities.shortcuts import executor as ex
        urls_path = self._make_urls_file()
        with patch.object(ex, "URLS_FILE", urls_path):
            result = ex.delete_url("existing", response_lang="en")
        self.assertTrue(result["success"])
        with open(urls_path, encoding="utf-8") as f:
            data = json.load(f)
        self.assertNotIn("existing", data)

    def test_save_shortcut_no_tmp_file_left_behind(self):
        from capabilities.shortcuts import executor as ex
        sc_path = self._make_shortcuts_file()
        parsed = {"target": "morning", "shortcut_commands": ["öffne Firefox", "öffne Spotify"]}
        with patch.object(ex, "SHORTCUTS_FILE", sc_path):
            ex.save_shortcut_desc(parsed, response_lang="en")
        dir_ = os.path.dirname(sc_path)
        tmp_files = [f for f in os.listdir(dir_) if f.endswith(".tmp")]
        self.assertEqual(tmp_files, [], f"Temp files left behind after save_shortcut_desc: {tmp_files}")

    def test_delete_shortcut_produces_valid_json(self):
        from capabilities.shortcuts import executor as ex
        sc_path = self._make_shortcuts_file()
        parsed = {"target": "work"}
        with patch.object(ex, "SHORTCUTS_FILE", sc_path):
            result = ex.delete_shortcut(parsed, response_lang="en")
        self.assertTrue(result["success"])
        with open(sc_path, encoding="utf-8") as f:
            data = json.load(f)
        self.assertNotIn("work", data)

    def test_save_url_original_preserved_on_exception(self):
        """If the atomic write fails entirely, the original file must survive intact."""
        from capabilities.shortcuts import executor as ex
        urls_path = self._make_urls_file()
        original = json.loads(Path(urls_path).read_text())

        # Make os.replace raise so the write never completes
        with patch.object(ex, "URLS_FILE", urls_path), \
             patch("os.replace", side_effect=OSError("Simulated failure")):
            try:
                ex.save_url({"target": "new", "url": "https://new.com", "url_title": "New"}, "en")
            except OSError:
                pass

        surviving = json.loads(Path(urls_path).read_text())
        self.assertEqual(surviving, original,
                         "Original file must be intact when atomic write fails")


if __name__ == "__main__":
    unittest.main()
