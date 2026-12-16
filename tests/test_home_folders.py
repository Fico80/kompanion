"""Home folder matching in the parser and what the LLM gets to see."""
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../backend")))

import memory  # noqa: E402

memory._DB_PATH = os.path.join(tempfile.mkdtemp(), "test_home_folders.db")
memory.init_db()


class TestFuzzyHomeDirWordBoundary(unittest.TestCase):
    """The fuzzy home-dir match must use word boundaries, not bare substring matching."""

    def _run_parse_path(self, command: str, home_dirs: list[str]) -> dict:
        """
        Run _parse_regex against a fake home with the given top-level dirs.
        Mocks _load_apps and _load_urls to return empty dicts so only the
        fuzzy home-dir branch is exercised.
        """
        import parser as _parser

        with tempfile.TemporaryDirectory() as fake_home:
            for d in home_dirs:
                os.makedirs(os.path.join(fake_home, d))

            with patch.object(_parser, "HOME", fake_home), \
                 patch.object(_parser, "_load_apps", return_value={}), \
                 patch.object(_parser, "_load_urls", return_value={}):
                result = _parser._parse_regex(command)

        return result

    def test_exact_word_match_succeeds(self):
        """'öffne Projects' must match ~/Projects."""
        result = self._run_parse_path("öffne Projects", ["Projects", "Downloads"])
        self.assertIsNotNone(result)
        self.assertIn("Projects", result.get("target", ""))

    def test_prefix_substring_does_not_match(self):
        """'pro' must NOT match ~/Projects."""
        result = self._run_parse_path("öffne pro ordner", ["Projects"])
        # If a result is returned, it must not be ~/Projects
        if result and result.get("action") == "open_path":
            self.assertNotIn("Projects", result.get("target", ""),
                             "'pro' must not fuzzy-match ~/Projects")

    def test_partial_word_does_not_match(self):
        """'uni' inside 'Kommunikation' must not match ~/Uni."""
        result = self._run_parse_path("Kommunikation", ["Uni", "Downloads"])
        if result and result.get("action") == "open_path":
            self.assertNotIn("Uni", result.get("target", ""),
                             "'uni' inside 'Kommunikation' must not match ~/Uni")

    def test_full_name_with_surrounding_words_matches(self):
        """'meine Uni Sachen' must still match ~/Uni."""
        result = self._run_parse_path("öffne meine Uni Sachen", ["Uni", "Downloads"])
        self.assertIsNotNone(result)
        if result:
            self.assertIn("Uni", result.get("target", ""),
                          "'Uni' as a standalone word must still match ~/Uni")

    def test_longer_match_preferred(self):
        """When both ~/Uni and ~/Universität match, the longer one wins."""
        result = self._run_parse_path("öffne Universität Ordner", ["Uni", "Universität"])
        if result and result.get("action") == "open_path":
            self.assertIn("Universität", result.get("target", ""),
                          "Longer matching dir must be preferred")


class TestHomeFolderSubdirs(unittest.TestCase):
    """_scan_home_folders hides subdirs for cloud LLMs, includes them for local ones."""

    def _run_scan(self, home_structure: dict, include_subdirs: bool) -> str:
        import parser as _parser
        with tempfile.TemporaryDirectory() as fake_home:
            for top, subdirs in home_structure.items():
                os.makedirs(os.path.join(fake_home, top))
                for sub in subdirs:
                    os.makedirs(os.path.join(fake_home, top, sub))
            with patch.object(_parser, "HOME", fake_home):
                return _parser._scan_home_folders(include_subdirs=include_subdirs)

    # --- cloud mode (include_subdirs=False) ---

    def test_cloud_top_level_included(self):
        result = self._run_scan({"Documents": [], "Projects": ["web", "api"], "Music": []}, False)
        self.assertIn("Documents", result)
        self.assertIn("Projects", result)
        self.assertIn("Music", result)

    def test_cloud_subdir_names_hidden(self):
        result = self._run_scan({"Projects": ["secret-client", "personal-diary", "work-api"]}, False)
        for subdir in ["secret-client", "personal-diary", "work-api"]:
            self.assertNotIn(subdir, result,
                             f"Cloud mode must not expose subdir '{subdir}'")

    def test_cloud_subdirs_keyword_absent(self):
        result = self._run_scan({"Projects": ["a", "b", "c"]}, False)
        self.assertNotIn("subdirs", result)

    # --- local mode (include_subdirs=True) ---

    def test_local_top_level_included(self):
        result = self._run_scan({"Projects": ["web", "api"]}, True)
        self.assertIn("Projects", result)

    def test_local_subdir_names_present(self):
        result = self._run_scan({"Projects": ["web", "api"]}, True)
        self.assertIn("web", result)
        self.assertIn("api", result)
        self.assertIn("subdirs", result)

    # --- shared behaviour ---

    def test_dotdirs_always_excluded(self):
        for include in (False, True):
            result = self._run_scan({".hidden": [], "Visible": []}, include)
            self.assertNotIn(".hidden", result)
            self.assertIn("Visible", result)

    def test_skip_dirs_always_excluded(self):
        for include in (False, True):
            result = self._run_scan({"snap": ["bin"], "venv": [], "Projects": []}, include)
            self.assertNotIn("snap", result)
            self.assertNotIn("venv", result)
            self.assertIn("Projects", result)

    # --- _is_local_llm URL detection ---

    def test_localhost_detected_as_local(self):
        import parser as _parser
        for url in ("http://localhost:11434", "http://127.0.0.1:8080/v1", "http://0.0.0.0:5000"):
            self.assertTrue(_parser._is_local_llm(url), f"{url!r} should be local")

    def test_cloud_url_not_local(self):
        import parser as _parser
        for url in ("https://integrate.api.nvidia.com/v1", "https://api.openai.com/v1"):
            self.assertFalse(_parser._is_local_llm(url), f"{url!r} should not be local")


if __name__ == "__main__":
    unittest.main()
