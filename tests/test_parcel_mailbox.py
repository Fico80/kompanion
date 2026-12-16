"""Second parcel-only mailbox: config, merging and per-account mail links."""
import os
import sys
import unittest
from datetime import datetime
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../backend')))
from capabilities.mail import executor as mail
from capabilities.parcels import executor as parcels

MAIN = {"MAIL_IMAP_HOST": "imap.main.at", "MAIL_USER": "me@main.at", "MAIL_PASSWORD": "x"}
SECOND = {"PARCEL_IMAP_HOST": "imap.gmail.com", "PARCEL_USER": "orders@gmail.com", "PARCEL_PASSWORD": "y"}


def _msg(account, uid, tracking, status="shipped"):
    return {"uid": uid, "account": account, "carrier": "DHL", "subject": f"Paket {tracking}",
            "date": datetime.now().astimezone().isoformat(), "status": status,
            "status_label": "Unterwegs", "tracking": tracking, "order": None}


class ParcelMailboxTests(unittest.TestCase):
    def setUp(self):
        parcels._cache.update(at=0.0, data=None)
        self.addCleanup(parcels._cache.update, at=0.0, data=None)

    def test_config_per_account(self):
        with patch.dict(os.environ, {**MAIN, **SECOND}, clear=True):
            self.assertEqual(mail._config()["user"], "me@main.at")
            cfg = mail._config("parcels")
            self.assertEqual(cfg["user"], "orders@gmail.com")
            self.assertEqual(cfg["web_url"], "https://mail.google.com")
            with self.assertRaises(ValueError):
                mail._config("../etc")
        with patch.dict(os.environ, MAIN, clear=True):
            self.assertIsNone(mail._config("parcels"))

    def test_parcels_merged_from_both_mailboxes(self):
        def fake_scan(cfg, days, account="main"):
            return [_msg(account, "7", f"TRACK{account.upper()}1")]

        with patch.dict(os.environ, {**MAIN, **SECOND}, clear=True), \
                patch.object(parcels, "_scan", side_effect=fake_scan):
            data = parcels.get_parcels()
        self.assertEqual({p["mail_account"] for p in data["parcels"]}, {"main", "parcels"})
        self.assertNotIn("warning", data)

    def test_only_parcel_mailbox_is_enough(self):
        with patch.dict(os.environ, SECOND, clear=True), \
                patch.object(parcels, "_scan", return_value=[_msg("parcels", "3", "ABC12345")]) as scan:
            data = parcels.get_parcels()
        self.assertTrue(data["configured"])
        self.assertEqual(scan.call_args.args[2], "parcels")
        self.assertEqual(data["parcels"][0]["mail_account"], "parcels")

    def test_same_login_scanned_once(self):
        same = {"PARCEL_IMAP_HOST": "IMAP.main.at", "PARCEL_USER": "Me@main.at", "PARCEL_PASSWORD": "x"}
        with patch.dict(os.environ, {**MAIN, **same}, clear=True), \
                patch.object(parcels, "_scan", return_value=[]) as scan:
            parcels.get_parcels()
        self.assertEqual(scan.call_count, 1)

    def test_one_failing_mailbox_keeps_the_other(self):
        def fake_scan(cfg, days, account="main"):
            if account == "main":
                raise OSError("timeout")
            return [_msg(account, "9", "XYZ98765")]

        with patch.dict(os.environ, {**MAIN, **SECOND}, clear=True), \
                patch.object(parcels, "_scan", side_effect=fake_scan):
            data = parcels.get_parcels()
            self.assertEqual(len(data["parcels"]), 1)
            self.assertIn("timeout", data["warning"])
            self.assertNotIn("x", data["warning"].replace("timeout", ""))  # no password leak
            self.assertIsNone(parcels._cache["data"])  # partial result not cached


class MailRouterAccountTests(unittest.TestCase):
    def test_account_param_reaches_executor_and_is_validated(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from api import mail as mail_api

        app = FastAPI()
        app.include_router(mail_api.router)
        client = TestClient(app, base_url="http://127.0.0.1:8000")
        with patch.dict(os.environ, {**MAIN, **SECOND}, clear=True), \
                patch.object(mail, "_inbox") as inbox:
            inbox.side_effect = OSError("no network in tests")
            self.assertEqual(client.get("/api/mail/5?account=bogus").status_code, 400)
            self.assertEqual(client.get("/api/mail/5?account=parcels").status_code, 502)
            self.assertEqual(inbox.call_args.args[0]["user"], "orders@gmail.com")


if __name__ == "__main__":
    unittest.main()
