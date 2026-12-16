"""Push-to-talk recording worker."""
import os

import requests
from PyQt6.QtCore import (
    QThread,
    pyqtSignal,
)

from .assistant import execute_command
from .commands import (
    _contextual_window_command,
    _word_count,
    is_overheard_conversation,
    is_recall_command,
    is_repeat_command,
    is_sleep_command,
    is_wait_command,
)
from .stt import transcribe


class AudioWorker(QThread):
    transcription_done = pyqtSignal(str)
    finished = pyqtSignal(bool, str, str, str, str, dict)  # success, message, transcript, parsed_summary, action, parsed

    def __init__(self, audio_path, repeat_command_getter=None, last_transcript_getter=None, window_context_getter=None, from_wake=False):
        super().__init__()
        self.audio_path = audio_path
        self.from_wake = from_wake  # hands-free recording: guard against overheard talk
        self.repeat_command_getter = repeat_command_getter
        self.last_transcript_getter = last_transcript_getter
        self.window_context_getter = window_context_getter

    def _summarize_parsed(self, parsed):
        action = parsed.get("action", "unbekannt")
        parts = [action]

        app = parsed.get("app_name") or parsed.get("target")
        if app:
            parts.append(str(app))

        target = parsed.get("target")
        if action in ("set_volume", "set_app_volume", "set_brightness") and target:
            parts.append(str(target))

        layout = parsed.get("layout")
        if layout:
            parts.append(layout)

        desktop = parsed.get("desktop")
        if desktop is not None:
            parts.append(f"Workspace {desktop + 1}")

        monitor = parsed.get("monitor")
        if monitor is not None:
            parts.append(f"Monitor {monitor}")

        return " · ".join(parts)

    def run(self):
        try:
            text = transcribe(self.audio_path)
            if not text:
                self.finished.emit(False, "Nothing understood or recording too short.", "", "", "", {})
                return

            self.transcription_done.emit(text)
            if self.from_wake and is_overheard_conversation(text):
                print(f"[WAKE] Ignored overheard conversation ({_word_count(text)} words).")
                self.finished.emit(False, "Sounded like a conversation, not a command. Ignored.", text, "Ignored", "voice_rejected", {})
                return
            if is_sleep_command(text):
                self.finished.emit(True, "Okay, listening only for the wake word again.", text, "Wake word mode", "voice_sleep", {})
                return
            if is_wait_command(text):
                self.finished.emit(True, "Okay, I will stay awake for a moment.", text, "Session extended", "voice_wait", {})
                return
            if is_recall_command(text):
                last_text = self.last_transcript_getter() if self.last_transcript_getter else ""
                if last_text:
                    self.finished.emit(True, f'You said: "{last_text}"', text, "Last command", "voice_recall", {})
                else:
                    self.finished.emit(False, "I do not have a previous command saved yet.", text, "Last command", "voice_recall", {})
                return
            if is_repeat_command(text):
                repeat_text = self.repeat_command_getter() if self.repeat_command_getter else ""
                if not repeat_text:
                    self.finished.emit(False, "I do not have a matching volume or brightness command to repeat.", text, "Repeat", "voice_repeat", {})
                    return
                data = execute_command(repeat_text)
                parsed = data.get("parsed", {})
                parsed_summary = f"Repeat: {self._summarize_parsed(parsed)}"
                result = data.get("result", {})
                success = result.get("success", False)
                msg = result.get("message", "Command repeated.")
                self.finished.emit(success, msg, text, parsed_summary, "voice_repeat", parsed)
                return

            context = self.window_context_getter() if self.window_context_getter else None
            handled, expanded_or_message = _contextual_window_command(text, context)
            command_text = expanded_or_message
            if handled and not command_text.startswith(("verschiebe ", "schließe ")):
                self.finished.emit(False, command_text, text, "Context", "voice_context", {})
                return
            if not handled:
                command_text = text

            # 2. Dispatch transcribed command directly to Backend API
            data = execute_command(command_text)
            parsed = data.get("parsed", {})
            parsed_summary = self._summarize_parsed(parsed)
            if handled:
                parsed_summary = f"Context: {parsed_summary}"
            action = parsed.get("action", "")
            result = data.get("result", {})
            if result.get("sequence_pending"):
                action = "command_sequence"
            success = result.get("success", False)
            msg = result.get("message", "Command executed.")
            self.finished.emit(success, msg, text, parsed_summary, action, parsed)

        except requests.exceptions.ConnectionError:
            self.finished.emit(False, "Backend offline. Is main.py running?", "", "", "", {})
        except Exception as e:
            self.finished.emit(False, str(e), "", "", "", {})
        finally:
            try:
                os.remove(self.audio_path)
            except OSError:
                pass
