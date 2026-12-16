import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../backend")))

import main
import executor
from parser import parse_command


class CommandSequenceParserTests(unittest.TestCase):
    def test_mixed_sequence_keeps_order(self):
        parsed = parse_command("Schließe Terminal, öffne WhatsApp und stell die Lautstärke auf 30 Prozent")
        self.assertEqual(parsed["action"], "command_sequence")
        self.assertEqual(
            [(step["parsed"]["action"], step["parsed"]["target"]) for step in parsed["parts"]],
            [("close_app", "konsole"), ("open_app", "zapzap"), ("set_volume", "30%")],
        )

    def test_english_and_sentence_boundaries(self):
        for text in ("Close Terminal and then open WhatsApp", "Schließe Terminal. Öffne WhatsApp."):
            with self.subTest(text=text):
                parsed = parse_command(text)
                self.assertEqual([step["parsed"]["action"] for step in parsed["parts"]], ["close_app", "open_app"])

    def test_existing_short_open_form_and_monitor_positions(self):
        parsed = parse_command("Öffne Terminal am linken Bildschirm und Passwörter am rechten Bildschirm")
        self.assertEqual(parsed["action"], "multi_open")
        self.assertEqual([part["monitor"] for part in parsed["parts"]], [0, 1])
        mixed = parse_command("Öffne Firefox und Discord und stell die Lautstärke auf 30 Prozent")
        self.assertEqual([part["parsed"]["action"] for part in mixed["parts"]], ["multi_open", "set_volume"])

    def test_diction_and_decimal_commas_are_preserved(self):
        for note in ('Brot und Milch kaufen und dann öffne WhatsApp', '"Brot; öffne WhatsApp"', "Brot; Milch"):
            with self.subTest(note=note):
                parsed = parse_command(f"Notiere {note}")
                self.assertEqual((parsed["action"], parsed["target"]), ("save_note", note))
        parsed = parse_command("Stell einen Timer auf 1,5 Minuten und öffne WhatsApp")
        self.assertEqual([part["parsed"]["target"] for part in parsed["parts"]], ["90", "zapzap"])
        parsed = parse_command("Notiere Brot und Milch; danach öffne WhatsApp")
        self.assertEqual(parsed["parts"][0]["parsed"]["target"], "Brot und Milch")
        parsed = parse_command("Notiere Brot und Milch, nächster Befehl: Öffne WhatsApp")
        self.assertEqual([part["parsed"]["target"] for part in parsed["parts"]], ["Brot und Milch", "zapzap"])


class CommandSequenceExecutionTests(unittest.TestCase):
    def setUp(self):
        state = patch.multiple(main, _pending_confirmation=None, _pending_selection=None, _pending_yesno=None,
                               _last_undo=None)
        state.start()
        self.addCleanup(state.stop)
        log = patch.object(main.mem, "log_command")
        log.start()
        self.addCleanup(log.stop)
        execute = patch.object(main, "execute_parsed_intent", side_effect=self.execute_step)
        self.execute = execute.start()
        self.addCleanup(execute.stop)

    @staticmethod
    def execute_step(parsed):
        return {"success": True, "message": parsed["action"]}

    def submit(self, command):
        return main._execute_command_locked(main.CommandRequest(command=command, source="voice"))["result"]

    def actions(self):
        return [call.args[0]["action"] for call in self.execute.call_args_list]

    def test_executes_all_steps_without_a_sleep(self):
        with patch.object(main.time, "sleep") as sleep:
            result = self.submit("Schließe Terminal, öffne WhatsApp und stell die Lautstärke auf 30 Prozent")
        self.assertTrue(result["success"])
        self.assertEqual(self.actions(), ["close_app", "open_app", "set_volume"])
        sleep.assert_not_called()

    def test_clarifies_before_executing_any_step(self):
        prompt = self.submit("Öffne Firefox und dann Brummelglump")
        self.assertTrue(prompt["sequence_pending"])
        self.execute.assert_not_called()
        self.assertTrue(self.submit("Schließe Terminal")["success"])
        self.assertEqual(self.actions(), ["open_app", "close_app"])

    def test_undo_can_be_a_step_and_targets_the_app_opened_before_it(self):
        result = self.submit("Öffne Firefox und dann rückgängig")
        self.assertTrue(result["success"])
        self.assertEqual(self.actions(), ["open_app", "close_app"])
        self.assertEqual(self.execute.call_args.args[0]["window_class"], "firefox")

    def test_confirmation_resumes_without_replaying_completed_steps(self):
        result = self.submit("Öffne Firefox und schließe alle Fenster und öffne WhatsApp")
        self.assertTrue(result["sequence_pending"])
        self.assertEqual(self.actions(), ["open_app"])
        self.assertTrue(self.submit("Ja.")["success"])
        self.assertEqual(self.actions(), ["open_app", "close_all_windows", "open_app"])

    def test_declining_confirmation_cancels_remaining_steps(self):
        self.assertTrue(self.submit("Schließe alle Fenster und öffne WhatsApp")["sequence_pending"])
        self.assertTrue(self.submit("Nein")["success"])
        self.execute.assert_not_called()
        self.assertIsNone(main._pending_yesno)

    def test_file_selection_resumes_the_sequence(self):
        self.execute.side_effect = [
            {"success": True, "message": "Bitte auswählen.", "pending_selection": ["/test/bericht.pdf"]},
            {"success": True, "message": "App geöffnet."},
        ]
        self.assertTrue(self.submit("Finde die Datei Bericht; danach öffne WhatsApp")["sequence_pending"])
        with patch.object(main.subprocess, "Popen") as launch:
            result = self.submit("eins")
        self.assertTrue(result["success"])
        self.assertEqual(launch.call_args.args[0], ["xdg-open", "/test/bericht.pdf"])
        self.assertEqual(self.actions(), ["search_files", "open_app"])

    def test_stops_after_failure_and_reports_completed_steps(self):
        self.execute.side_effect = [{"success": True, "message": "Terminal geschlossen."},
                                    {"success": False, "message": "WhatsApp fehlt."}]
        result = self.submit("Schließe Terminal, öffne WhatsApp und stell die Lautstärke auf 30 Prozent")
        self.assertFalse(result["success"])
        self.assertIn("Terminal geschlossen.", result["message"])
        self.assertIn("Schritt 2", result["message"])
        self.assertEqual(self.actions(), ["close_app", "open_app"])

    def test_api_runs_the_voice_sequence(self):
        from fastapi.testclient import TestClient

        with TestClient(main.app, base_url="http://127.0.0.1:8000") as client:
            response = client.post("/api/execute", json={"command": "Schließe Terminal und öffne WhatsApp", "source": "voice"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["result"]["success"])
        self.assertEqual(self.actions(), ["close_app", "open_app"])


class OpenSequenceTimingTests(unittest.TestCase):
    def test_legacy_open_and_shortcut_wait_only_between_steps(self):
        for count in (1, 2, 3, 5):
            parts = [{"action": "open_app", "target": f"app{index}", "app_name": f"app{index}"} for index in range(count)]
            for action, delay in (("multi_open", 0.5), ("run_shortcut", 0.4)):
                with self.subTest(count=count, action=action):
                    events = []
                    with patch.object(executor.subprocess, "Popen", side_effect=lambda *_, **__: events.append("start")), \
                            patch.object(executor.time, "sleep", side_effect=events.append), \
                            patch("parser._parse_single_command", side_effect=parts):
                        result = executor.execute_parsed_intent({
                            "action": action, "parts": parts, "shortcut_commands": ["open"] * count,
                        })
                    self.assertTrue(result["success"])
                    self.assertEqual(events, ["start"] + [delay, "start"] * (count - 1))
