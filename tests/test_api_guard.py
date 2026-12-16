"""Local API protection: foreign hosts, cross-site writes, masked secrets in settings."""
import os
import sys
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../backend")))

from shared import request_guard  # noqa: E402

CORS = ["http://127.0.0.1:8000", "http://localhost:8000"]


class RequestGuardTests(unittest.TestCase):
    def test_localhost_names_pass(self):
        for host in ("127.0.0.1:8000", "localhost:8000", "[::1]:8000", "LOCALHOST"):
            self.assertIsNone(request_guard.check_request("GET", host, None, CORS), host)

    def test_foreign_host_is_rejected(self):
        # DNS rebinding: attacker domain resolving to 127.0.0.1
        self.assertIsNotNone(request_guard.check_request("GET", "evil.example:8000", None, CORS))
        self.assertIsNotNone(request_guard.check_request("GET", None, None, CORS))

    def test_extra_host_from_env(self):
        with mock.patch.dict(os.environ, {"ASSISTANT_ALLOWED_HOSTS": "192.168.1.20, kompanion.lan"}):
            self.assertIsNone(request_guard.check_request("GET", "192.168.1.20:8000", None, CORS))
            self.assertIsNone(request_guard.check_request("GET", "kompanion.lan", None, CORS))

    def test_cross_site_write_is_rejected(self):
        self.assertIsNotNone(request_guard.check_request("POST", "127.0.0.1:8000", "https://evil.example", CORS))
        # sandboxed iframes (mail viewer) send Origin: null
        self.assertIsNotNone(request_guard.check_request("DELETE", "127.0.0.1:8000", "null", CORS))
        # another local app on a different port
        self.assertIsNotNone(request_guard.check_request("POST", "127.0.0.1:8000", "http://127.0.0.1:3000", CORS))

    def test_same_origin_and_non_browser_writes_pass(self):
        self.assertIsNone(request_guard.check_request("POST", "127.0.0.1:8000", "http://127.0.0.1:8000", CORS))
        self.assertIsNone(request_guard.check_request("POST", "[::1]:8000", "http://[::1]:8000", CORS))
        self.assertIsNone(request_guard.check_request("POST", "127.0.0.1:8000", None, CORS))  # listener, curl

    def test_cross_site_read_is_left_to_cors(self):
        self.assertIsNone(request_guard.check_request("GET", "127.0.0.1:8000", "https://evil.example", CORS))


class ApiGuardEndpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            from fastapi.testclient import TestClient
        import main
        cls.main = main
        cls.client = TestClient(main.app, base_url="http://127.0.0.1:8000")
        cls.foreign = TestClient(main.app, base_url="http://evil.example:8000")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.env = Path(tmp.name) / ".env"
        self.env.write_text("LLM_MODEL=qwen\nMAIL_PASSWORD=hunter2\n# STT_API_KEY=\n")
        patcher = mock.patch.object(self.main, "ENV_FILE", self.env)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_foreign_host_gets_403(self):
        self.assertEqual(self.foreign.get("/api/settings").status_code, 403)

    def test_cross_site_post_gets_403_and_changes_nothing(self):
        resp = self.client.post(
            "/api/settings", content='{"LLM_BASE_URL": "http://evil.example"}',
            headers={"Origin": "https://evil.example", "Content-Type": "text/plain"},
        )
        self.assertEqual(resp.status_code, 403)
        self.assertNotIn("evil", self.env.read_text())

    def test_secrets_are_masked(self):
        data = self.client.get("/api/settings").json()
        self.assertEqual(data["LLM_MODEL"], "qwen")
        self.assertEqual(data["MAIL_PASSWORD"], self.main.SECRET_MASK)
        self.assertEqual(data["STT_API_KEY"], "")  # unset secrets stay empty
        self.assertNotIn("hunter2", self.client.get("/api/settings").text)

    def test_saving_mask_keeps_secret(self):
        resp = self.client.post("/api/settings", json={
            "MAIL_PASSWORD": self.main.SECRET_MASK, "LLM_MODEL": "llama",
        }, headers={"Origin": "http://127.0.0.1:8000"})
        self.assertEqual(resp.status_code, 200)
        text = self.env.read_text()
        self.assertIn("MAIL_PASSWORD=hunter2", text)
        self.assertIn("LLM_MODEL=llama", text)

    def test_new_secret_is_saved(self):
        self.client.post("/api/settings", json={"MAIL_PASSWORD": "neu"})
        self.assertIn("MAIL_PASSWORD=neu", self.env.read_text())

    def test_line_break_cannot_inject_keys(self):
        resp = self.client.post("/api/settings", json={"LLM_MODEL": "x\nLLM_BASE_URL=http://evil.example"})
        self.assertEqual(resp.status_code, 400)
        self.assertNotIn("evil", self.env.read_text())


if __name__ == "__main__":
    unittest.main()
