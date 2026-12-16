"""Dashboard volume poll: one wpctl call, pactl only as fallback."""
import os
import subprocess
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../backend')))
from capabilities.audio import executor as audio


class VolumeStateTests(unittest.TestCase):
    def test_wpctl_single_call(self):
        for out, expected in [("Volume: 0.76\n", (76, False)), ("Volume: 0.30 [MUTED]\n", (30, True)),
                              ("Volume: 1.15\n", (115, False))]:
            with patch.object(audio.subprocess, "run", return_value=SimpleNamespace(stdout=out, returncode=0)) as run:
                self.assertEqual(audio.get_volume_state(), expected)
            run.assert_called_once()

    def test_falls_back_to_pactl(self):
        with patch.object(audio.subprocess, "run", side_effect=FileNotFoundError("wpctl")), \
                patch.object(audio, "get_current_volume", return_value="42%"), \
                patch.object(audio, "is_muted", return_value=True):
            self.assertEqual(audio.get_volume_state(), (42, True))
        with patch.object(audio.subprocess, "run", return_value=SimpleNamespace(stdout="", returncode=1)), \
                patch.object(audio, "get_current_volume", return_value=None), \
                patch.object(audio, "is_muted", return_value=False):
            self.assertEqual(audio.get_volume_state(), (None, False))


if __name__ == "__main__":
    unittest.main()
