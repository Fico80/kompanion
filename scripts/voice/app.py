"""Wires keyboard, wake word, recorder, HUD and TTS together; main() entry point."""
import os
import subprocess
import sys
import tempfile
import threading
import time

from evdev import ecodes
from PyQt6.QtCore import (
    QTimer,
)
from PyQt6.QtWidgets import QApplication

from . import config
from .assistant import _SPEAK_ACTIONS
from .config import _env_int, load_env
from .hud import OverlayWindow
from .keyboard import KeyboardListenerThread, find_keyboards
from .media import forget_paused_media, pause_media_for_voice, resume_media_after_voice
from .recorder import AudioWorker
from .tts import speak
from .wakeword import WakeWordThread


class VoiceAssistantApp:
    def __init__(self, keyboards, wake_word_mode=False, wake_word="hey_jarvis_v0.1"):
        self.keyboards = keyboards

        # Cooldown to prevent duplicate triggers from multiple virtual evdev devices
        self.last_trigger_time = 0.0
        self.cooldown_seconds = 0.4

        # Create transparent Overlay HUD window
        self.overlay = OverlayWindow()

        # State tracking
        self.is_recording = False
        self.rec_proc = None
        self.rec_path = None
        self.worker = None
        self.last_repeatable_command = ""
        self.last_user_transcript = ""
        self._session_misses = 0  # consecutive "not understood" results in wake mode
        self.last_window_context = None
        self.last_window_move_back_command = ""

        # Wake-Word thread (optional)
        self.wake_word_thread = None
        self._result_shown_at = 0.0   # timestamp when last result was displayed
        if wake_word_mode:
            self.wake_word_thread = WakeWordThread(wake_word)
            self.wake_word_thread.wakeword_detected.connect(self.on_wakeword_detected)
            self.wake_word_thread.audio_ready.connect(self.on_wake_audio_ready)
            self.wake_word_thread.session_expired.connect(self.on_session_expired)
            self.wake_word_thread.error_occurred.connect(self.on_wakeword_error)
            self.wake_word_thread.start()

            # Poll every second. If session is active and result display is done, show "Ready...".
            self._session_poll = QTimer()
            self._session_poll.setInterval(1000)
            self._session_poll.timeout.connect(self._poll_session_hud)
            self._session_poll.start()

        # Keyboard thread always available as push-to-talk fallback
        self.listener_thread = KeyboardListenerThread(self.keyboards)
        self.listener_thread.key_pressed.connect(self.on_hotkey_triggered)
        self.listener_thread.start()

    def on_hotkey_triggered(self):
        current_time = time.time()
        if current_time - self.last_trigger_time < self.cooldown_seconds:
            return  # Ignore duplicate trigger within cooldown period
        self.last_trigger_time = current_time

        if not self.is_recording:
            # Start recording state
            pause_media_for_voice()
            fd, self.rec_path = tempfile.mkstemp(suffix=".wav", prefix="assistant_")
            os.close(fd)
            self.rec_proc = subprocess.Popen(
                ["arecord", "-f", "cd", "-t", "wav", self.rec_path],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            self.is_recording = True
            self.overlay.show_overlay("listening", "Listening...")
        else:
            # Stop recording and process
            if self.rec_proc:
                self.rec_proc.terminate()
                self.rec_proc.wait()
            self.rec_proc = None
            self.is_recording = False

            self.overlay.update_state("processing", "Understanding audio...")
            
            # Dispatch background transcription & execution threads
            self.worker = AudioWorker(
                self.rec_path,
                self.get_repeatable_command,
                self.get_last_user_transcript,
                self.get_window_context,
            )
            self.worker.transcription_done.connect(self.on_transcription_received)
            self.worker.finished.connect(self.on_process_completed)
            self.worker.start()

    # --- Wake-Word callbacks ---

    def on_wakeword_detected(self):
        """Wake word fired, or session onset, so show the HUD."""
        self.overlay.show_overlay("listening", "Listening...")

    def on_wake_audio_ready(self, path):
        """Wake-word thread recorded speech, hand off to AudioWorker."""
        self.overlay.update_state("processing", "Understanding audio...")
        self.worker = AudioWorker(
            path,
            self.get_repeatable_command,
            self.get_last_user_transcript,
            self.get_window_context,
            from_wake=True,
        )
        self.worker.transcription_done.connect(self.on_transcription_received)
        self.worker.finished.connect(self.on_process_completed)
        self.worker.start()

    def on_session_expired(self):
        """Session timed out, hide the HUD."""
        self.overlay.hide_overlay()
        resume_media_after_voice()

    def _poll_session_hud(self):
        """Every second, transition the result into session color or hide when done."""
        wt = self.wake_word_thread
        if not wt:
            return
        if self._result_shown_at is None:
            return  # TTS still playing, keep green until speech finishes.
        result_done = time.time() - self._result_shown_at > 2.0
        if not result_done:
            return
        current_state = self.overlay.orb.state
        if current_state not in ("success", "error"):
            return  # already transitioned or in listening/processing state
        if wt._in_session():
            # Seamless color change to the session state without fade out/in.
            self.overlay.update_state("session", "Ready...")
        else:
            # No session, so now we can hide.
            self.overlay.hide_overlay()

    def on_wakeword_error(self, msg):
        print(f"[WAKE] {msg}")
        self.overlay.show_result(False, f"Wake-Word: {msg}")

    # --- Shared callbacks ---

    def on_transcription_received(self, text):
        self.overlay.update_state("processing", f'Understood:\n"{text}"')

    def get_repeatable_command(self):
        return self.last_repeatable_command

    def get_last_user_transcript(self):
        return self.last_user_transcript

    def get_window_context(self):
        if not self.last_window_context:
            return None
        return {
            **self.last_window_context,
            "move_back_command": self.last_window_move_back_command,
        }

    @staticmethod
    def _inverse_window_move_command(parsed):
        layout = parsed.get("layout")
        if layout == "right":
            return "verschiebe aktives fenster links"
        if layout == "left":
            return "verschiebe aktives fenster rechts"

        monitor = parsed.get("monitor")
        if monitor == 1:
            return "verschiebe aktives fenster auf linken monitor"
        if monitor == 0:
            return "verschiebe aktives fenster auf rechten monitor"

        from_desktop = parsed.get("from_desktop")
        if from_desktop is not None:
            return f"verschiebe aktives fenster auf arbeitsfläche {from_desktop + 1}"

        return ""

    def _remember_window_context(self, parsed):
        action = parsed.get("action")
        if action not in ("open_app", "open_url", "open_path", "move_window"):
            return
        window_class = parsed.get("window_class")
        app_ref = parsed.get("app_name") or parsed.get("target") or window_class
        if window_class:
            app_ref = window_class
        if not app_ref:
            return
        self.last_window_context = {
            "app_ref": app_ref,
            "app_name": parsed.get("app_name") or app_ref,
            "window_class": window_class,
            "window_title": parsed.get("window_title"),
        }
        if action == "move_window" and not parsed.get("restore_previous"):
            inverse = self._inverse_window_move_command(parsed)
            if inverse:
                self.last_window_move_back_command = inverse

    @staticmethod
    def _is_repeatable_action(action, parsed_summary):
        if action in ("set_volume", "set_app_volume"):
            return any(marker in parsed_summary for marker in (" +", " -"))
        if action == "set_brightness":
            return any(marker in parsed_summary for marker in ("Heller +", "Dunkler -"))
        return False

    def on_process_completed(self, success, message, transcript, parsed_summary, action, parsed):
        lines = []
        if transcript:
            lines.append(f'Heard: "{transcript}"')
        if parsed_summary:
            lines.append(f"Action: {parsed_summary}")
        lines.append(message)
        self.overlay.show_result(success, "\n".join(lines))
        # TTS actions: hold green until speech finishes (_speak_then_extend sets this)
        speak_result = success and (action in _SPEAK_ACTIONS or action == "command_sequence")
        self._result_shown_at = None if (speak_result and self.wake_word_thread) else time.time()
        if success and transcript and action not in {"voice_sleep", "voice_wait", "voice_repeat", "voice_recall"}:
            self.last_user_transcript = transcript
        if success and transcript and self._is_repeatable_action(action, parsed_summary):
            self.last_repeatable_command = transcript
        if success and parsed:
            self._remember_window_context(parsed)
        if success and action in ("media_control", "control_spotify"):
            forget_paused_media()  # User took explicit playback control, so stop auto-resume/pause.

        wt = self.wake_word_thread
        if action == "voice_rejected":
            self._session_misses = 0
            if wt:
                wt.end_session(wt.failed_wake_rearm_seconds)
            QTimer.singleShot(1500, self.overlay.hide_overlay)
            QTimer.singleShot(1500, resume_media_after_voice)
            return
        if action == "voice_sleep":
            if wt:
                wt.end_session()
            QTimer.singleShot(1200, self.overlay.hide_overlay)
            QTimer.singleShot(1200, resume_media_after_voice)
            return
        if action == "voice_wait":
            if wt:
                wt.set_busy(False)
                wt.extend_session(wt.local_wait_seconds)
                self.overlay.close_timer.stop()
            QTimer.singleShot(900, lambda: self.overlay.update_state("session", "Ready..."))
            return

        # When wake-word mode is active and command succeeded:
        # suppress the auto-hide so _poll_session_hud can do a seamless colour transition.
        if wt and success:
            self.overlay.close_timer.stop()

        if speak_result:
            def _speak_then_extend():
                speak(message, response_lang=(parsed or {}).get("lang", "en"))
                self._result_shown_at = time.time()  # TTS done, start 2 s countdown to "Ready..."
                if wt:
                    wt.set_busy(False)
                    wt.extend_session()
                else:
                    resume_media_after_voice()
            threading.Thread(target=_speak_then_extend, daemon=True).start()
        else:
            if wt:
                # Not understood: allow one retry, but a second miss in a row means
                # we are most likely listening to a conversation, so go back to
                # wake-word mode instead of re-opening the session forever.
                if not success and action in ("", "unknown"):
                    self._session_misses += 1
                else:
                    self._session_misses = 0
                give_up = self._session_misses >= _env_int("WAKE_MAX_SESSION_MISSES", 2)

                def _finish_wake_cycle():
                    time.sleep(0.8)
                    wt.set_busy(False)
                    if give_up:
                        self._session_misses = 0
                        wt.end_session(wt.failed_wake_rearm_seconds)  # HUD poll hides the overlay
                    else:
                        wt.extend_session()  # on error: keep session open so user can retry
                threading.Thread(target=_finish_wake_cycle, daemon=True).start()
            else:
                resume_media_after_voice()

    def shutdown(self):
        if self.wake_word_thread:
            self.wake_word_thread.stop()
            self.wake_word_thread.wait()
        self.listener_thread.stop()
        self.listener_thread.wait()
        if self.rec_proc:
            self.rec_proc.terminate()
            self.rec_proc.wait()


def main():
    import argparse
    load_env()
    config.HUD_STYLE = os.environ.get("HUD_STYLE", "kompanion").lower()
    config.HUD_POSITION = os.environ.get("HUD_POSITION", "bottom-right").lower()
    _hotkey_name = os.environ.get("HOTKEY_KEY", "KEY_RIGHTCTRL").strip()
    config.HOTKEY = getattr(ecodes, _hotkey_name, ecodes.KEY_RIGHTCTRL)
    os.environ["QT_QPA_PLATFORM"] = "xcb"
    stt_key = os.environ.get("STT_API_KEY", "")
    whisper_url = os.environ.get("WHISPER_BASE_URL", "")
    if not whisper_url and not stt_key:
        print("Error: no STT configured. Set STT_API_KEY or WHISPER_BASE_URL.")
        sys.exit(1)

    parser = argparse.ArgumentParser(description="Local Assistant voice listener")
    parser.add_argument("--wakeword", action="store_true",
                        help="Enable wake-word mode with openWakeWord and VAD")
    parser.add_argument("--wake-word-model",
                        default=os.environ.get("WAKE_WORD", "hey_jarvis_v0.1"),
                        help="openWakeWord model name. Default: hey_jarvis_v0.1")
    args = parser.parse_args()

    # Also respect WAKE_WORD_ENABLED=1 in .env
    wake_word_mode = args.wakeword or os.environ.get("WAKE_WORD_ENABLED", "0") == "1"

    keyboards = find_keyboards()
    if not keyboards and not wake_word_mode:
        print(f"Error: no keyboard with '{_hotkey_name}' found.")
        sys.exit(1)

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    if wake_word_mode:
        print(f"Wake-word mode active. Model: {args.wake_word_model}")
        print("Right Ctrl is still available as push-to-talk.")
    else:
        print(f"Kompanion overlay listener active on {len(keyboards)} keyboard(s).")
        print("Right Ctrl starts, stops and runs voice control.")
    print("Press Ctrl+C in the terminal to exit.")

    controller = VoiceAssistantApp(keyboards,
                                   wake_word_mode=wake_word_mode,
                                   wake_word=args.wake_word_model)

    # Graceful exit signal handler
    import signal
    def sigint_handler(*args):
        print("\nStopping Kompanion overlay listener...")
        controller.shutdown()
        app.quit()
        sys.exit(0)
        
    signal.signal(signal.SIGINT, sigint_handler)

    # Keep Python signal handler responsive inside Qt event loop
    timer = QTimer()
    timer.start(200)
    timer.timeout.connect(lambda: None)

    sys.exit(app.exec())
