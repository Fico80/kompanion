"""Job application tracker: recognition, grouping into applications, voice parser, API."""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../backend')))
import memory
from capabilities.jobs import classifier as c
from capabilities.jobs import executor as jobs_exec
from capabilities.jobs import store
from capabilities.jobs.parser import parse_jobs

RECEIPT = "Vielen Dank für Ihre Bewerbung. Wir werden Ihre Unterlagen sorgfältig prüfen und melden uns."
REJECT = "Vielen Dank für Ihr Interesse. Leider müssen wir Ihnen mitteilen, dass wir uns für andere Kandidaten entschieden haben."
INVITE = "Wir möchten Sie gerne zu einem persönlichen Gespräch einladen. Falls Sie leider verhindert sind, melden Sie sich."


class ClassifierTests(unittest.TestCase):
    def test_linkedin_sent_and_noise(self):
        r = c.classify("Filip, your application was sent to REWE International AG", "LinkedIn",
                       "jobs-noreply@linkedin.com", "")
        self.assertEqual((r["status"], r["company"]), ("applied", "REWE International AG"))
        for noise in ["Filip, apply now to ‘Data Analyst at tipp3’", "UNIQA Insurance Group is hiring for a Analytics role",
                      "New jobs similar to Data Engineer at Helvetia", "2 people viewed your profile"]:
            self.assertIsNone(c.classify(noise, "LinkedIn", "jobs-noreply@linkedin.com", ""), noise)

    def test_status_from_body_with_identical_subject(self):
        subject = "Deine Bewerbung bei GBTEC als (Junior) Data Scientist (m/w/d)"
        first = c.classify(subject, "GBTEC Recruiting", "Recruiting@gbtec.com", RECEIPT)
        last = c.classify(subject, "GBTEC Recruiting", "Recruiting@gbtec.com", REJECT)
        self.assertEqual((first["company"], first["position"]), ("GBTEC", "(Junior) Data Scientist"))
        self.assertEqual((first["status"], last["status"]), ("received", "rejected"))

    def test_invitation_with_weak_leider_is_interview(self):
        r = c.classify("Einladung zum Telefoninterview", "Karriere@at.zurich.com", "Karriere@at.zurich.com", INVITE)
        self.assertEqual((r["status"], r["company"]), ("interview", "Zurich"))

    def test_callback_request_is_message_and_prefix_is_no_company(self):
        r = c.classify("Bitte um Rückruf - Ihre Bewerbung für die Stelle Studentenjob Business Analyst (m/w/d)",
                       "Eva Weiermair", "eva.weiermair@hofer.at", "Leider konnte ich Sie telefonisch nicht erreichen.")
        self.assertEqual(r["status"], "message")
        self.assertEqual(r["company"], "Hofer")       # person's name ignored -> domain
        self.assertEqual(r["position"], "Studentenjob Business Analyst")

    def test_sender_cleanup(self):
        cases = {
            ("SIMACEK GmbH (via hokify)", "x@hokify.com"): "SIMACEK GmbH",
            ("Hiring-Team von REWE Lager & Transport", "notifications@recruiting.rewe-group.jobs"): "REWE Lager & Transport",
            ("Siemens P&O Talent Acquisition", "noreply@successfactors.com"): "Siemens",
            ("UNIQA Karriere", "careers@uniqagroup.com"): "UNIQA",
            ("Back Office Recruiting", "bewerbung@oenb.at"): "Oenb",
            ("noreply@raiffeisenbank.at", "noreply@raiffeisenbank.at"): "Raiffeisenbank",
        }
        for (name, addr), expected in cases.items():
            r = c.classify("Vielen Dank für Ihre Bewerbung", name, addr, RECEIPT)
            self.assertEqual(r["company"], expected, name)

    def test_polite_rejections(self):
        for body in [
            "Da Deine Fähigkeiten nicht genau mit unseren Anforderungen übereinstimmen, bedauern wir Dir mitteilen zu "
            "müssen, dass wir Dir keinen freien Praktikumsplatz in unserem Haus anbieten können.",
            "Mit großem Bedauern teilen wir Ihnen mit, dass die Wahl auf eine andere Person gefallen ist.",
            "Wir haben einem anderen Kandidaten den Vorzug gegeben.",
            "We regret that we cannot offer you the position.",
        ]:
            self.assertEqual(c.status_from_text("Deine Bewerbung bei KPMG", "herzlichen Dank für Deine Bewerbung. " + body),
                             "rejected", body)
        # a receipt promising an answer is still a receipt
        self.assertEqual(c.status_from_text("KPMG - Deine Bewerbung ist abgeschlossen",
                                            "Vielen Dank für die Bewerbung bei KPMG! Die Bewerbung ist hiermit abgeschlossen "
                                            "und wird nun von unserem Recruiting-Team bearbeitet."), "received")

    def test_position_from_body(self):
        r = c.classify("Deine Bewerbung bei KPMG", "KPMG People Management", "x@successfactors.com",
                       "herzlichen Dank für Deine Bewerbung auf die Position Praktikum Strategic Risk Management Banking "
                       "und für das Interesse.")
        self.assertEqual(r["position"], "Praktikum Strategic Risk Management Banking")
        r = c.classify("Vielen Dank für Ihre Bewerbung", "UNIQA Karriere", "careers@uniqagroup.com",
                       "Danke für Ihre Bewerbung für die Stelle Praktikum im Bereich Data Analytics (w/m/d) in unserem Haus.")
        self.assertEqual(r["position"], "Praktikum im Bereich Data Analytics")

    def test_out_of_office_and_portal_reminders_ignored(self):
        self.assertIsNone(c.classify("Automatische Antwort: Rückmeldung Bewerbung", "HR", "hr@firma.at", ""))
        self.assertIsNone(c.classify("Jetzt ganz einfach deine Bewerbung für Analyst abschließen", "hokify Jobsuche",
                                     "noreply@hokify.com", ""))
        r = c.classify("✈️ Deine Bewerbung als Data Analyst (m/w/d)", "hokify Jobsuche", "noreply@hokify.com", "")
        self.assertEqual((r["status"], r["company"], r["position"]), ("applied", None, "Data Analyst"))

    def test_company_matching(self):
        self.assertTrue(c.same_company_name("Magenta", "Magenta Telekom"))
        self.assertTrue(c.same_company_name("Ströck", "Bäckerei Ströck"))
        self.assertTrue(c.same_company_name("REWE International AG", "REWE Lager & Transport"))
        self.assertFalse(c.same_company_name("Wien Energie", "Wiener Linien"))
        self.assertFalse(c.same_company_name("AG", "AFRY"))

    def test_llm_answer_parsing(self):
        ok = c.parse_llm_answer('Hier: {"company": "Rheinmetall", "position": "Praktikant (m/w/d)", "status": "received"}')
        self.assertEqual(ok, {"status": "received", "company": "Rheinmetall", "position": "Praktikant"})
        self.assertIsNone(c.parse_llm_answer("kein json"))
        self.assertIsNone(c.parse_llm_answer('{"status": "hacked", "company": null}')["status"])


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = patch.object(memory, "_DB_PATH", str(Path(self.tmp.name) / "memory.db"))
        p.start()
        self.addCleanup(p.stop)
        store._schema_ready = False
        memory.init_db()
        self.n = 0

    def _mail(self, subject, name, addr, body, days_ago):
        self.n += 1
        info = c.classify(subject, name, addr, body)
        info["status"] = info["status"] or "received"
        date = (datetime.now().astimezone() - timedelta(days=days_ago)).isoformat(timespec="minutes")
        return store.record_mail({"message_id": f"<m{self.n}@x>", "uid": str(self.n), "date": date, "subject": subject,
                                  "sender": name, "sender_addr": addr}, info)

    def test_lifecycle_linkedin_then_company(self):
        a = self._mail("Filip, your application was sent to REWE International AG", "LinkedIn",
                       "jobs-noreply@linkedin.com", "", 3)
        b = self._mail("Vielen Dank für Ihre Bewerbung", "REWE Lager & Transport",
                       "notification@recruiting.rewe-group.jobs", RECEIPT, 2)
        d = self._mail("Ihre Bewerbung wurde an die Fachabteilung weitergeleitet", "Hiring-Team von REWE Lager & Transport",
                       "notifications@recruiting.rewe-group.jobs", "Ihre Bewerbung wurde weitergeleitet.", 1)
        self.assertEqual(a, b)
        self.assertEqual(a, d)
        app = store.list_applications()[0]
        self.assertEqual((app["status"], len(app["history"])), ("review", 3))
        self.assertEqual(app["company"], "REWE International AG")

    def test_different_positions_same_company_stay_separate(self):
        a = self._mail("Ihre Bewerbung Praktikum im Bereich Data Analytics", "UNIQA Karriere", "careers@uniqagroup.com", RECEIPT, 40)
        self._mail("Ihre Bewerbung Praktikum im Bereich Data Analytics", "UNIQA Karriere", "careers@uniqagroup.com", REJECT, 30)
        b = self._mail("Ihre Bewerbung Studentische:r Mitarbeiter:in Reporting", "UNIQA Karriere", "careers@uniqagroup.com", RECEIPT, 5)
        self.assertNotEqual(a, b)
        statuses = {x["position"]: x["status"] for x in store.list_applications()}
        self.assertEqual(statuses["Praktikum im Bereich Data Analytics"], "rejected")
        self.assertEqual(statuses["Studentische:r Mitarbeiter:in Reporting"], "received")

    def test_late_receipt_does_not_downgrade(self):
        self._mail("Deine Bewerbung bei KPMG", "KPMG", "x@successfactors.com", INVITE, 2)
        self._mail("Deine Bewerbung bei KPMG", "KPMG", "x@successfactors.com", RECEIPT, 1)
        self.assertEqual(store.list_applications()[0]["status"], "interview")

    def test_manual_edit_archive_delete(self):
        app_id = self._mail("Deine Bewerbung bei Magenta", "Magenta Telekom", "x@onlyfy.jobs", RECEIPT, 1)
        self.assertTrue(store.update_application(app_id, status="rejected", archived=True))
        self.assertEqual(store.list_applications(), [])
        self.assertEqual(store.list_applications(include_archived=True)[0]["status"], "rejected")
        with self.assertRaises(ValueError):
            store.update_application(app_id, status="nonsense")
        self.assertTrue(store.delete_application(app_id))
        self.assertEqual(store.known_message_ids(["<m1@x>"]), {"<m1@x>"})   # never re-imported

    def test_corrections_survive_rebuild(self):
        kpmg = self._mail("Deine Bewerbung bei KPMG", "KPMG", "x@successfactors.com", RECEIPT, 5)
        afry = self._mail("Thank you for applying to AFRY", "AFRY", "x@afry.com", "Thank you for applying.", 4)
        spam = self._mail("Deine Bewerbung bei Werbefirma", "Werbefirma", "x@werbe.at", RECEIPT, 3)
        store.update_application(kpmg, status="rejected")
        store.update_application(afry, archived=True, company="AFRY Austria")
        store.delete_application(spam)
        store.reset_for_rebuild()
        self.assertEqual(store.list_applications(include_archived=True), [])
        self.n = 0                               # same Message-IDs as before, like re-reading the mailbox
        self._mail("Deine Bewerbung bei KPMG", "KPMG", "x@successfactors.com", RECEIPT, 5)
        self._mail("Thank you for applying to AFRY", "AFRY", "x@afry.com", "Thank you for applying.", 4)
        self._mail("Deine Bewerbung bei Werbefirma", "Werbefirma", "x@werbe.at", RECEIPT, 3)
        self.assertEqual(store.apply_overrides(), 3)
        apps = {a["company"]: a for a in store.list_applications(include_archived=True)}
        self.assertEqual(set(apps), {"KPMG", "AFRY Austria"})
        self.assertEqual(apps["KPMG"]["status"], "rejected")
        self.assertTrue(apps["AFRY Austria"]["archived"])

    def test_overview_follow_up_and_stale(self):
        self._mail("Deine Bewerbung bei ADMIRAL", "ADMIRAL", "x@onlyfy.jobs", RECEIPT, 20)
        self._mail("Thank you for applying to AFRY", "AFRY", "x@afry.com", "Thank you for applying.", 90)
        self._mail("Deine Bewerbung bei Zurich", "Zurich", "x@zurich.com", REJECT, 30)
        with patch.object(jobs_exec.mail, "_config", return_value={"user": "x"}), \
                patch.object(jobs_exec.scanner, "trigger"):
            data = jobs_exec.get_overview()
        apps = {a["company"]: a for a in data["applications"]}
        self.assertTrue(apps["ADMIRAL"]["follow_up"] and apps["ADMIRAL"]["visible"])
        self.assertTrue(apps["AFRY"]["stale"] and not apps["AFRY"]["visible"])
        self.assertFalse(apps["Zurich"]["visible"])            # old rejection leaves the card
        self.assertEqual((data["counts"]["open"], data["counts"]["stale"]), (1, 1))


class LlmPostponeTests(unittest.TestCase):
    def test_unreachable_llm_postpones_recent_mails_only(self):
        from capabilities.jobs import scanner
        info = {"status": None, "company": "X", "position": None, "company_from": "sender"}
        now = datetime.now().astimezone()
        with patch.object(scanner, "llm_complete", return_value=None):
            self.assertIsNone(scanner._resolve(dict(info), "s", "x", "", now.isoformat()))
            old = scanner._resolve(dict(info), "s", "x", "", (now - timedelta(days=30)).isoformat())
        self.assertEqual(old["status"], "received")        # waited long enough -> rule-based fallback
        with patch.object(scanner, "llm_complete", return_value='{"status": "interview", "company": "X"}'):
            self.assertEqual(scanner._resolve(dict(info), "s", "x", "", now.isoformat())["status"], "interview")


class ParserTests(unittest.TestCase):
    def test_queries(self):
        for text in ["was gibt's neues bei meinen bewerbungen", "wie stehen meine bewerbungen", "bewerbungen",
                     "any news on my job applications"]:
            self.assertEqual((parse_jobs(text) or {}).get("action"), "query_jobs", text)

    def test_other_intents_untouched(self):
        for text in ["notiz: bewerbung bei kpmg schreiben", "erinnere mich die bewerbung abzuschicken",
                     "what applications are running", "neue aufgabe bewerbung fertig machen"]:
            self.assertIsNone(parse_jobs(text), text)


class ApiTests(unittest.TestCase):
    def test_validation(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from api import mail as mail_api

        app = FastAPI()
        app.include_router(mail_api.router)
        client = TestClient(app, base_url="http://127.0.0.1:8000")
        with patch.object(store, "update_application", side_effect=ValueError("invalid status")):
            self.assertEqual(client.patch("/api/jobs/1", json={"status": "x"}).status_code, 400)
        with patch.object(store, "update_application", return_value=False):
            self.assertEqual(client.patch("/api/jobs/1", json={"archived": True}).status_code, 404)
        with patch.object(store, "delete_application", return_value=False):
            self.assertEqual(client.delete("/api/jobs/9").status_code, 404)


if __name__ == "__main__":
    unittest.main()
