"""Spotify execution: play response handling."""
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../backend")))

import memory  # noqa: E402

memory._DB_PATH = os.path.join(tempfile.mkdtemp(), "test_spotify.db")
memory.init_db()


class TestSpotifyPlayResponseChecked(unittest.TestCase):
    """control_spotify must surface a failure when the play endpoint returns a non-2xx status."""

    def _make_mock_response(self, status_code: int) -> MagicMock:
        resp = MagicMock()
        resp.status_code = status_code
        resp.raise_for_status = MagicMock()
        return resp

    def _make_search_response(self, result_type: str, uri: str, name: str) -> MagicMock:
        resp = MagicMock()
        resp.status_code = 200
        resp.raise_for_status = MagicMock()
        if result_type == "track":
            resp.json.return_value = {
                "tracks": {"items": [{"uri": uri, "name": name, "artists": [{"name": "Artist"}]}]}
            }
        elif result_type == "playlist":
            resp.json.return_value = {
                "playlists": {"items": [{"uri": uri, "name": name}]}
            }
        elif result_type == "artist":
            resp.json.return_value = {
                "artists": {"items": [{"uri": uri, "name": name}]}
            }
        return resp

    def _run(self, search_type: str, play_status: int, response_lang: str = "en"):
        import auth.spotify as sa
        from capabilities.spotify import executor as sp_exec

        uri = f"spotify:{search_type}:abc123"
        search_resp = self._make_search_response(search_type, uri, f"Test {search_type.capitalize()}")
        play_resp = self._make_mock_response(play_status)

        call_count = [0]

        def fake_request(method, endpoint, **kwargs):
            if method == "GET" and endpoint == "/me/player/devices":
                dev_resp = MagicMock()
                dev_resp.status_code = 200
                dev_resp.json.return_value = {"devices": [{"id": "dev1", "is_active": True, "type": "Computer"}]}
                return dev_resp
            if method == "GET" and endpoint == "/search":
                return search_resp
            if method == "PUT" and endpoint == "/me/player/play":
                call_count[0] += 1
                return play_resp
            r = MagicMock()
            r.status_code = 200
            return r

        with patch.object(sa, "is_authenticated", return_value=True), \
             patch.object(sa, "request", side_effect=fake_request):
            result = sp_exec.control_spotify(
                f"search_{search_type}", query=f"test {search_type}", response_lang=response_lang
            )

        return result, call_count[0]

    # --- track ---

    def test_track_play_204_success(self):
        result, calls = self._run("track", 204)
        self.assertTrue(result["success"], f"204 must succeed: {result}")
        self.assertEqual(calls, 1)

    def test_track_play_403_returns_failure(self):
        result, calls = self._run("track", 403)
        self.assertFalse(result["success"], f"403 must fail: {result}")
        self.assertIn("403", result["message"])

    def test_track_play_404_returns_failure(self):
        result, _ = self._run("track", 404)
        self.assertFalse(result["success"])
        self.assertIn("404", result["message"])

    # --- playlist ---

    def test_playlist_play_204_success(self):
        result, _ = self._run("playlist", 204)
        self.assertTrue(result["success"])

    def test_playlist_play_403_returns_failure(self):
        result, _ = self._run("playlist", 403)
        self.assertFalse(result["success"])
        self.assertIn("403", result["message"])

    # --- artist ---

    def test_artist_play_204_success(self):
        result, _ = self._run("artist", 204)
        self.assertTrue(result["success"])

    def test_artist_play_403_returns_failure(self):
        result, _ = self._run("artist", 403)
        self.assertFalse(result["success"])
        self.assertIn("403", result["message"])

    def test_play_error_message_german(self):
        result, _ = self._run("track", 403, response_lang="de")
        self.assertFalse(result["success"])
        self.assertIn("403", result["message"])
        self.assertIn("Spotify", result["message"])


if __name__ == "__main__":
    unittest.main()
