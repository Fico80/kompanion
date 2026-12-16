"""Pauses playing media while the user speaks and resumes it afterwards."""
import subprocess
import threading

from .config import _env_bool


class MediaPauseManager:
    def __init__(self):
        self._paused_players = set()
        self._lock = threading.Lock()

    def pause_for_voice(self):
        """Pause active MPRIS players and remember only players we paused."""
        if not _env_bool("VOICE_PAUSE_MEDIA_ON_TRIGGER", True):
            return
        try:
            players = subprocess.run(
                ["playerctl", "-l"],
                capture_output=True,
                text=True,
                timeout=0.5,
            )
        except Exception:
            return
        if players.returncode != 0:
            return

        for player in players.stdout.splitlines():
            player = player.strip()
            if not player:
                continue
            try:
                status = subprocess.run(
                    ["playerctl", "-p", player, "status"],
                    capture_output=True,
                    text=True,
                    timeout=0.5,
                )
                if status.returncode != 0 or status.stdout.strip().lower() != "playing":
                    continue
                subprocess.run(
                    ["playerctl", "-p", player, "pause"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=0.5,
                )
                with self._lock:
                    self._paused_players.add(player)
            except Exception:
                continue

    def resume_after_voice(self):
        if not _env_bool("VOICE_RESUME_MEDIA_ON_SLEEP", True):
            self.clear()
            return
        with self._lock:
            players = list(self._paused_players)
            self._paused_players.clear()
        for player in players:
            try:
                status = subprocess.run(
                    ["playerctl", "-p", player, "status"],
                    capture_output=True,
                    text=True,
                    timeout=0.5,
                )
                if status.returncode == 0 and status.stdout.strip().lower() == "paused":
                    subprocess.run(
                        ["playerctl", "-p", player, "play"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=0.5,
                    )
            except Exception:
                continue

    def clear(self):
        with self._lock:
            self._paused_players.clear()


_MEDIA_PAUSE_MANAGER = MediaPauseManager()


def pause_media_for_voice():
    _MEDIA_PAUSE_MANAGER.pause_for_voice()


def resume_media_after_voice():
    _MEDIA_PAUSE_MANAGER.resume_after_voice()


def forget_paused_media():
    _MEDIA_PAUSE_MANAGER.clear()
