"""Guards that keep the wake-word session from executing overheard conversation."""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../scripts")))

from voice import commands, wakeword  # noqa: E402

# Shortened versions of real transcripts that were executed as commands.
OVERHEARD = [
    "Er spielt Ball und er ist eben ein anderer Spieler, ist so,\n was ist denn der Zwischengang?\n"
    " Und er ist gestanden und Ball springt so auf und kommt so\n zu ihm.\n Will so wegschießen.",
    "Ah ja, ja, ja.\n Weißt du wo die Wohnung hat?\n Nein, du hast nicht gesagt wo die suchen.",
    "Sie können nicht absteigen, ich sehe es eine super Saison gewesen. Ja aber es ist noch komplett "
    "Anfang, es sind erst 5-6 Spiele gespielt worden und wir schauen mal weiter.",
]

COMMANDS = [
    "öffne Firefox",
    "Öffne Firefox und Discord auf Desktop 2 links",
    "spiel Musik von Daft Punk auf Spotify",
    "notiere dass ich morgen Brot und Milch kaufen muss und den Zahnarzt anrufen sollte",
    "erinnere mich in 10 Minuten an die Pizza im Ofen",
    "wie wird das Wetter morgen",
]


class OverheardConversationTests(unittest.TestCase):
    def test_real_conversations_are_rejected(self):
        for text in OVERHEARD:
            with self.subTest(text=text[:40]):
                self.assertTrue(commands.is_overheard_conversation(text))

    def test_normal_commands_pass(self):
        for text in COMMANDS:
            with self.subTest(text=text):
                self.assertFalse(commands.is_overheard_conversation(text))

    def test_long_note_dictation_passes(self):
        dictation = [
            "Notiere zukünftige Companion Features:\n 1 Browser Use für Web Navigation, so dass du wirklich den\n"
            " kompletten Browser\n navigieren kannst, 2 gemischte Multi-Commands, 3 Vision Module für den Bildschirm",
            "Füge zur Notiz zukünftige Companion Features hinzu.\n Das ist ein Test. Wir wollen mal schauen,\n"
            " ob das dazu geadet wird und ob es auch mit mehreren Zeilen klappt.",
            "Ergänze Notiz-Kompanion-Features.\n Wir wollen ein Systemeinstellungs-Ding machen, wo man alles\n"
            " einstellen kann, ohne dass man in die Datei gehen muss, einfach über die Oberfläche.",
        ]
        for text in dictation:
            with self.subTest(text=text[:40]):
                self.assertFalse(commands.is_overheard_conversation(text))

    def test_empty_is_not_conversation(self):
        self.assertFalse(commands.is_overheard_conversation(""))

    def test_word_limit_is_configurable(self):
        self.assertTrue(commands.is_overheard_conversation("öffne bitte jetzt sofort Firefox", max_words=3))
        os.environ["WAKE_MAX_COMMAND_WORDS"] = "3"
        try:
            self.assertTrue(commands.is_overheard_conversation("öffne bitte jetzt sofort Firefox"))
        finally:
            del os.environ["WAKE_MAX_COMMAND_WORDS"]


class LocalControlPhraseTests(unittest.TestCase):
    def test_short_phrases_still_work(self):
        self.assertTrue(commands.is_wait_command("Moment bitte"))
        self.assertTrue(commands.is_wait_command("warte kurz"))
        self.assertTrue(commands.is_repeat_command("nochmal"))
        self.assertTrue(commands.is_repeat_command("mach das noch mal"))

    def test_phrases_inside_long_sentences_are_ignored(self):
        self.assertFalse(commands.is_wait_command("ja warte mal einen Moment ich muss kurz mit ihm reden"))
        self.assertFalse(commands.is_repeat_command("das Spiel haben wir dann nochmal verloren gegen die anderen"))


class RecordCapTests(unittest.TestCase):
    def test_default_record_cap_is_short(self):
        os.environ.pop("WAKE_MAX_RECORD_SECONDS", None)
        thread = wakeword.WakeWordThread()
        self.assertEqual(thread.max_record_blocks, int(60 * 1000 / thread.BLOCK_MS))

    def test_record_cap_from_env(self):
        os.environ["WAKE_MAX_RECORD_SECONDS"] = "8"
        try:
            thread = wakeword.WakeWordThread()
            self.assertEqual(thread.max_record_blocks, 100)
        finally:
            del os.environ["WAKE_MAX_RECORD_SECONDS"]


if __name__ == "__main__":
    unittest.main()
