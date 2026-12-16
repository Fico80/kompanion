"""Mail capability: voice parsing, message parsing helpers, endpoint validation (no real IMAP)."""
import email
import os
import sys
import unittest
import warnings
from unittest import mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../backend")))

from capabilities.mail import executor as mail_exec  # noqa: E402
from capabilities.mail.parser import parse_mail  # noqa: E402
from parser import parse_command  # noqa: E402


class MailParserTests(unittest.TestCase):
    def test_query_phrases(self):
        for text in ["Welche neuen Mails gibt es?", "Habe ich neue E-Mails?", "gibt es neue Mails",
                     "check my email", "any new emails", "Posteingang"]:
            with self.subTest(text=text):
                self.assertEqual(parse_command(text)["action"], "query_mail")

    def test_read_phrases_with_sender(self):
        cases = {
            "Was steht in der Mail von Max?": "Max",
            "Fasse die Mail von Amazon zusammen": "Amazon",
            "was schreibt Max in seiner Mail": "Max",
            "was will Anna in der Mail": "Anna",
            "what does the email from John say": "John",
        }
        for text, sender in cases.items():
            with self.subTest(text=text):
                res = parse_command(text)
                self.assertEqual(res["action"], "read_mail")
                self.assertEqual(res["mail_sender"], sender)

    def test_read_latest(self):
        for text in ["Lies mir die letzte Mail vor", "lies mir die neueste Mail vor", "read the latest email"]:
            with self.subTest(text=text):
                res = parse_command(text)
                self.assertEqual(res["action"], "read_mail")
                self.assertIsNone(res["mail_sender"])

    def test_other_commands_not_hijacked(self):
        self.assertEqual(parse_command("notiere schreib Max eine Mail")["action"], "save_note")
        self.assertEqual(parse_command("erinnere mich in 10 Minuten Mail an Max schicken")["action"], "set_timer")
        self.assertEqual(parse_command("füge Mail an Chef schreiben zu meinen Aufgaben hinzu")["action"], "add_task")
        self.assertIsNone(parse_mail("öffne firefox", "öffne Firefox"))


class MailHelperTests(unittest.TestCase):
    def test_html_to_text_drops_scripts_and_styles(self):
        html = "<html><head><style>p{color:red}</style></head><body><p>Hallo <b>Max</b></p>" \
               "<script>alert(1)</script><p>Zweite Zeile</p></body></html>"
        text = mail_exec._html_to_text(html)
        self.assertIn("Hallo Max", text)
        self.assertIn("Zweite Zeile", text)
        self.assertNotIn("alert", text)
        self.assertNotIn("color", text)

    def test_bodies_prefers_plain_and_keeps_html(self):
        raw = (
            "From: =?utf-8?q?M=C3=BCller?= <m@example.com>\r\nSubject: Test\r\n"
            "MIME-Version: 1.0\r\nContent-Type: multipart/alternative; boundary=XX\r\n\r\n"
            "--XX\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nPlain body\r\n"
            "--XX\r\nContent-Type: text/html; charset=utf-8\r\n\r\n<p>HTML body</p>\r\n--XX--\r\n"
        )
        plain, html = mail_exec._bodies(email.message_from_string(raw))
        self.assertEqual(plain, "Plain body")
        self.assertIn("HTML body", html)
        self.assertEqual(mail_exec._sender("=?utf-8?q?M=C3=BCller?= <m@example.com>"), ("Müller", "m@example.com"))

    def test_uid_validation(self):
        self.assertEqual(mail_exec._valid_uid("4099"), b"4099")
        for bad in ["", "1:*", "1,2", "abc", "4099 FLAGS", "../x"]:
            with self.subTest(uid=bad):
                with self.assertRaises(ValueError):
                    mail_exec._valid_uid(bad)

    def test_not_configured(self):
        with mock.patch.dict(os.environ, {"MAIL_IMAP_HOST": "", "MAIL_USER": "", "MAIL_PASSWORD": ""}):
            self.assertFalse(mail_exec.get_unread_mail()["configured"])
            self.assertIsNone(mail_exec.get_message("1"))
            res = mail_exec.query_mail({"lang": "de"})
            self.assertFalse(res["success"])
            self.assertIn("nicht eingerichtet", res["message"])


class MarkAllReadTests(unittest.TestCase):
    def test_marks_the_full_unread_snapshot_in_batches(self):
        uids = [str(uid).encode() for uid in range(1, 502)]
        with mock.patch.object(mail_exec, "_config", return_value={"host": "example.test"}) as config, \
                mock.patch.object(mail_exec, "_inbox") as inbox, \
                mock.patch.object(mail_exec, "invalidate_cache") as invalidate:
            imap = inbox.return_value.__enter__.return_value
            imap.uid.side_effect = [("OK", [b" ".join(uids)]), ("OK", []), ("OK", [])]
            self.assertEqual(mail_exec.mark_all_read(), 501)
            config.assert_called_once_with()
            inbox.assert_called_once_with({"host": "example.test"}, readonly=False)
            self.assertEqual(imap.uid.call_args_list, [
                mock.call("SEARCH", None, "UNSEEN"),
                mock.call("STORE", b",".join(uids[:500]), "+FLAGS.SILENT", r"(\Seen)"),
                mock.call("STORE", uids[-1], "+FLAGS.SILENT", r"(\Seen)"),
            ])
            invalidate.assert_called_once_with()

    def test_invalidates_the_cache_after_a_partial_failure(self):
        unread = b" ".join(str(uid).encode() for uid in range(1, 502))
        with mock.patch.object(mail_exec, "_config", return_value={"host": "example.test"}), \
                mock.patch.object(mail_exec, "_inbox") as inbox, \
                mock.patch.object(mail_exec, "invalidate_cache") as invalidate:
            imap = inbox.return_value.__enter__.return_value
            imap.uid.side_effect = [("OK", [unread]), ("OK", []), ("NO", [])]
            with self.assertRaises(RuntimeError):
                mail_exec.mark_all_read()
            invalidate.assert_called_once_with()


class MailEndpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            from fastapi.testclient import TestClient
        import main
        cls.client = TestClient(main.app, base_url="http://127.0.0.1:8000")

    def test_invalid_uid_rejected(self):
        with mock.patch.dict(os.environ, {"MAIL_IMAP_HOST": "imap.example.com", "MAIL_USER": "u", "MAIL_PASSWORD": "p"}):
            self.assertEqual(self.client.get("/api/mail/1:*").status_code, 400)
            self.assertEqual(self.client.post("/api/mail/abc/read").status_code, 400)

    def test_activity_carries_mail_uid(self):
        import main
        with mock.patch.object(main, "_execute_command_locked",
                               return_value={"result": {"success": True, "message": "Mail von X", "mail_uid": "42"}}):
            before = self.client.get("/api/activity").json()["last_id"]
            self.client.post("/api/execute", json={"command": "lies mir die letzte Mail vor", "source": "voice"})
            items = self.client.get(f"/api/activity?after={before}").json()["items"]
        self.assertEqual(items[-1]["mail_uid"], "42")
        self.assertEqual(items[-1]["source"], "voice")


if __name__ == "__main__":
    unittest.main()
