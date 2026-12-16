"""Focus timer, habits, transit and parcels — with temporary DB / mocked network."""
import os
import sys
import tempfile
import time
import unittest
import warnings
from datetime import date, timedelta
from unittest import mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../backend")))

import memory  # noqa: E402
from capabilities.focus import executor as focus  # noqa: E402
from capabilities.habits import store as habits  # noqa: E402
from capabilities.parcels import executor as parcels  # noqa: E402
from capabilities.transit import executor as transit  # noqa: E402
from parser import parse_command  # noqa: E402


class FocusTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(focus.subprocess, "run")
        self.run = patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(focus.stop)

    def test_start_mutes_and_stop_unmutes(self):
        st = focus.start(25)
        self.assertEqual(st["phase"], "focus")
        self.assertAlmostEqual(st["remaining"], 25 * 60, delta=2)
        dnd_calls = [c.args[0] for c in self.run.call_args_list if c.args[0][0] == "kwriteconfig6"]
        self.assertIn("plasmanotifyrc", dnd_calls[-1])
        self.assertNotIn("--delete", dnd_calls[-1])
        focus.stop()
        last = [c.args[0] for c in self.run.call_args_list if c.args[0][0] == "kwriteconfig6"][-1]
        self.assertIn("--delete", last)
        self.assertEqual(focus.status()["phase"], "idle")

    def test_focus_end_counts_round_and_starts_break(self):
        focus.start(25)
        rounds = focus.status()["rounds"]
        focus._on_focus_end()
        st = focus.status()
        self.assertEqual(st["phase"], "break")
        self.assertEqual(st["rounds"], rounds + 1)

    def test_voice_commands(self):
        self.assertEqual(parse_command("starte Fokus")["action"], "focus_start")
        self.assertEqual(parse_command("Fokus 50 Minuten")["focus_minutes"], 50)
        self.assertEqual(parse_command("Fokus beenden")["action"], "focus_stop")
        self.assertEqual(parse_command("wie lange noch Fokus")["action"], "focus_status")
        self.assertEqual(parse_command("Timer 5 Minuten")["action"], "set_timer")
        self.assertEqual(parse_command("notiere Fokus auf Python legen")["action"], "save_note")


class HabitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.object(memory, "_DB_PATH", os.path.join(self.tmp.name, "test.db"))
        patcher.start()
        self.addCleanup(patcher.stop)
        habits._schema_ready = False
        self.addCleanup(setattr, habits, "_schema_ready", False)
        memory.init_db()

    def test_add_check_streak(self):
        h = habits.add_habit("Sport", "🏃")
        today = date.today()
        for i in range(3):   # today, yesterday, day before
            habits.set_done(h["id"], True, (today - timedelta(days=i)).isoformat())
        sport = habits.list_habits()[0]
        self.assertTrue(sport["done_today"])
        self.assertEqual(sport["streak"], 3)
        self.assertEqual(len(sport["week"]), 7)
        self.assertTrue(sport["week"][-1]["done"])

    def test_streak_survives_unchecked_today(self):
        h = habits.add_habit("Lesen")
        habits.set_done(h["id"], True, (date.today() - timedelta(days=1)).isoformat())
        self.assertEqual(habits.list_habits()[0]["streak"], 1)
        self.assertFalse(habits.list_habits()[0]["done_today"])

    def test_voice_check_only_for_known_habit(self):
        habits.add_habit("Sport")
        res = parse_command("Sport erledigt")
        self.assertEqual(res["action"], "habit_check")
        self.assertEqual(parse_command("Milch erledigt")["action"], "complete_task")
        self.assertEqual(parse_command("Sport doch nicht erledigt")["action"], "habit_uncheck")

    def test_archive(self):
        h = habits.add_habit("Wasser")
        habits.archive_habit(h["id"])
        self.assertEqual(habits.list_habits(), [])

    def test_empty_name_rejected(self):
        with self.assertRaises(ValueError):
            habits.add_habit("   ")


MONITOR_PAYLOAD = {"data": {"monitors": [
    {"locationStop": {"properties": {"attributes": {"rbl": 4252}}},
     "lines": [{"name": "U2", "towards": "KARLSPLATZ", "type": "ptMetro", "realtimeSupported": True,
                "departures": {"departure": [{"departureTime": {"countdown": c}} for c in (1, 4, 9, 12, 15)]}}]},
    {"locationStop": {"properties": {"attributes": {"rbl": 2593}}},
     "lines": [{"name": "25", "towards": "Floridsdorf", "type": "ptTram",
                "departures": {"departure": [{"departureTime": {"countdown": 3}}]}},
               {"name": "95A", "towards": "Irgendwo", "type": "ptBusCity",
                "departures": {"departure": [{"departureTime": {"countdown": 2}}]}}]},
], "trafficInfos": [{"title": "Störung U2", "description": "x", "relatedLines": ["U2"]},
                    {"title": "Störung 13A", "relatedLines": ["13A"]}]}}

STOPS = [{"name": "Donauspital", "rbl": [4252], "lines": ["U2"]},
         {"name": "Trondheimgasse", "rbl": [2593], "lines": ["25"]}]


class TransitTests(unittest.TestCase):
    def test_parse_filters_lines_and_disruptions(self):
        data = transit._parse_monitors(MONITOR_PAYLOAD, STOPS)
        self.assertEqual([l["line"] for l in data["stops"][1]["lines"]], ["25"])   # 95A filtered out
        u2 = data["stops"][0]["lines"][0]
        self.assertEqual(u2["towards"], "Karlsplatz")
        self.assertEqual(u2["departures"], [1, 4, 9, 12])
        self.assertEqual([d["title"] for d in data["disruptions"]], ["Störung U2"])

    def test_voice(self):
        self.assertEqual(parse_command("wann fährt die U2")["transit_line"], "U2")
        self.assertEqual(parse_command("wann kommt der 25er")["transit_line"], "25")
        self.assertEqual(parse_command("Abfahrten")["action"], "query_transit")

    def test_execute_answer(self):
        data = {"configured": True, **transit._parse_monitors(MONITOR_PAYLOAD, STOPS)}
        with mock.patch.object(transit, "get_departures", return_value=data):
            msg = transit.execute({"action": "query_transit", "lang": "de", "transit_line": "U2"})["message"]
        self.assertIn("U2 → Karlsplatz (Donauspital): 1, 4, 9 Minuten", msg)


class ParcelTests(unittest.TestCase):
    def test_status_and_tracking(self):
        self.assertEqual(parcels._status("Ihr Paket wurde zugestellt")[0], "delivered")
        self.assertEqual(parcels._status("Ihre Sendung ist heute in Zustellung")[0], "out")
        self.assertEqual(parcels._status("Versandt: Kopfhörer")[0], "shipped")
        self.assertEqual(parcels._tracking_number("https://www.post.at/s/sendungsdetails?snr=1234567890123456789012"),
                         "1234567890123456789012")
        self.assertEqual(parcels._tracking_number("Ihre Sendungsnummer: JJD000390012345678"), "JJD000390012345678")

    def test_group_newest_mail_wins(self):
        now = time.time()
        iso = lambda h: time.strftime("%Y-%m-%dT%H:%M%z", time.localtime(now - h * 3600))
        msgs = [
            {"uid": "1", "carrier": "DHL", "subject": "Unterwegs", "date": iso(30), "status": "shipped",
             "status_label": "Unterwegs", "tracking": "JJD1", "order": None},
            {"uid": "2", "carrier": "DHL", "subject": "In Zustellung", "date": iso(2), "status": "out",
             "status_label": "In Zustellung", "tracking": "JJD1", "order": None},
            {"uid": "3", "carrier": "Amazon", "subject": "Bestellt", "date": iso(5), "status": "ordered",
             "status_label": "Bestellt", "tracking": None, "order": "302-1234567-1234567"},
        ]
        result = parcels._group(msgs)
        self.assertEqual(len(result), 2)
        dhl = result[0]
        self.assertEqual((dhl["status"], dhl["mail_uid"], len(dhl["history"])), ("out", "2", 2))
        self.assertIn("JJD1", dhl["tracking_url"])


class ParcelRecognitionTests(unittest.TestCase):
    def test_subject_decides_over_body(self):
        # Amazon "Dispatched" mails say "will be delivered" in the body -> still on its way.
        self.assertEqual(parcels._status_for("Dispatched: ‘VETAIN Soja Crispies...’",
                                             "Your package will be delivered tomorrow.")[0], "shipped")
        self.assertEqual(parcels._status_for("Out for delivery: ‘Nutri + Creapure’", "")[0], "out")
        self.assertEqual(parcels._status_for("Ordered: ‘Clarks Baskets’", "")[0], "ordered")
        self.assertEqual(parcels._status_for("Deine Bestellung wird bald geliefert", "")[0], "shipped")
        self.assertEqual(parcels._status_for("Info zu Ihrer Bestellung", "Ihr Paket wurde zugestellt.")[0], "delivered")
        self.assertEqual(parcels._status_for("Info", "Die Zustellung erfolgt morgen, es wird zugestellt.")[0], "unknown")

    def test_candidates_and_noise(self):
        cand = lambda subject, addr: parcels._is_candidate({"subject": subject, "from_addr": addr})
        self.assertTrue(cand("Sendungsverfolgungsnummer für Bestellung AT2615313", "info@allereifen365.at"))
        self.assertTrue(cand("Dispatched: ‘VETAIN’", "versandbestaetigung@amazon.de"))
        for subject in ["Reminder about your upcoming Subscribe & Save delivery", "Save 35% off up to €125",
                        "Did your recent Amazon order meet your expectations?", "Rechnung zur Bestellung AT2615313"]:
            self.assertFalse(cand(subject, "no-reply@amazon.de"), subject)
        self.assertFalse(cand("Deine Bestellung wird bald geliefert", "info@mail.foodora.at"))

    def test_title_and_carrier(self):
        self.assertEqual(parcels._title("Dispatched: ‘VETAIN Soja Crispies Kakao...’"), "VETAIN Soja Crispies Kakao...")
        self.assertEqual(parcels._carrier("info@allereifen365.at", "allereifen365", "Versand mit GLS"), "GLS")
        self.assertEqual(parcels._carrier("info@shop.at", "Mein Shop", ""), "Mein Shop")

    def test_order_and_tracking_number_join(self):
        iso = time.strftime("%Y-%m-%dT%H:%M%z")
        base = {"carrier": "GLS", "status_label": "Unterwegs", "status": "shipped", "date": iso, "account": "parcels"}
        result = parcels._group([
            {**base, "uid": "1", "subject": "Versandbereit Bestellung AT1", "tracking": None, "order": "AT1"},
            {**base, "uid": "2", "subject": "Sendungsverfolgungsnummer", "tracking": "ZD1V90BN", "order": "AT1"},
        ])
        self.assertEqual(len(result), 1)
        self.assertEqual(len(result[0]["history"]), 2)
        self.assertIn("ZD1V90BN", result[0]["tracking_url"])

    def test_old_undelivered_parcels_disappear(self):
        old = time.strftime("%Y-%m-%dT%H:%M%z", time.localtime(time.time() - 15 * 86400))
        msg = {"uid": "1", "carrier": "Amazon", "subject": "Dispatched", "date": old, "status": "shipped",
               "status_label": "Unterwegs", "tracking": None, "order": "303-0278913-7322723"}
        self.assertEqual(parcels._group([msg]), [])


class EndpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            from fastapi.testclient import TestClient
        import main
        cls.client = TestClient(main.app, base_url="http://127.0.0.1:8000")

    def test_invalid_task_due_rejected(self):
        self.assertEqual(self.client.post("/api/tasks", json={"text": "x", "due": "morgen"}).status_code, 400)

    def test_focus_roundtrip(self):
        with mock.patch.object(focus.subprocess, "run"):
            self.assertEqual(self.client.post("/api/focus/start", json={"minutes": 1}).json()["phase"], "focus")
            self.assertEqual(self.client.post("/api/focus/stop").json()["phase"], "idle")

    def test_upnext_shape(self):
        with mock.patch("capabilities.calendar.executor.get_upcoming_events", return_value=None), \
             mock.patch("capabilities.tasks.google.list_open", return_value=None):
            data = self.client.get("/api/upnext").json()
        self.assertEqual(set(data), {"event", "tasks", "calendar_connected"})
        self.assertFalse(data["calendar_connected"])


if __name__ == "__main__":
    unittest.main()
