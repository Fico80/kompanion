"""Wake-word mode: openWakeWord + VAD session loop."""
import os
import subprocess
import tempfile
import time

from PyQt6.QtCore import (
    QThread,
    pyqtSignal,
)

from . import config
from .media import pause_media_for_voice


class WakeWordThread(QThread):
    wakeword_detected = pyqtSignal()   # Show HUD "Listening..."
    audio_ready       = pyqtSignal(str)  # path to recorded WAV, ready for Whisper
    session_expired   = pyqtSignal()   # Session timed out, back to wake-word mode.
    error_occurred    = pyqtSignal(str)

    DEVICE_RATE    = 48000  # native mic rate — avoids PipeWire resampling artifacts
    RATE           = 16000  # OWW model input rate
    CHANNELS       = 1
    BLOCK_MS       = 80
    BLOCK_SAMPLES  = int(DEVICE_RATE * BLOCK_MS / 1000)   # 3840 samples per block at 48kHz
    # webrtcvad requires 10/20/30 ms sub-frames; 48kHz is supported
    VAD_FRAME_MS   = 30
    VAD_FRAME_SAMPLES = int(DEVICE_RATE * VAD_FRAME_MS / 1000)  # 1440 samples per frame
    WW_THRESHOLD   = 0.60
    WAKE_REARM_SECONDS = 1.5  # short guard after ending a session
    FAILED_WAKE_REARM_SECONDS = 2.0  # longer guard after false wake with no speech
    WAKE_CONSECUTIVE_BLOCKS = 2  # 2 x 80 ms above threshold before wake fires
    WAKE_VAD_GRACE_BLOCKS = 6  # accept wake scores only near detected speech
    SILENCE_BLOCKS   = 25   # 25 x 80 ms = 2.0 s silence, ends the utterance.
    NO_SPEECH_BLOCKS = 25   # 25 x 80 ms = 2.0 s silence after wake-word, gives up.
    MIN_SPEECH_BLOCKS = 4   # 4 x 80 ms = 320 ms min speech
    ONSET_BLOCKS   = 2      # 2 consecutive speech blocks to start session recording
    PRE_ROLL_BLOCKS = 6     # 6 x 80 ms = 480 ms pre-roll before trigger
    SESSION_TIMEOUT = 5.0  # seconds after last command execution
    LOCAL_WAIT_SECONDS = 30.0
    WAKE_MAX_RECORD_SECONDS = 60.0  # longer recordings are overheard conversation (note dictation fits)

    def __init__(self, wake_word: str = "hey_jarvis_v0.1"):
        super().__init__()
        self.wake_word = wake_word
        self.running   = True
        self._busy     = False          # True while AudioWorker is processing
        self._session_until = 0.0       # timestamp until session mode is active
        self._wake_disabled_until = 0.0
        self.session_timeout = self._read_float_env("WAKE_SESSION_TIMEOUT", self.SESSION_TIMEOUT)
        _silence_secs = self._read_float_env("WAKE_SILENCE_SECONDS", self.SILENCE_BLOCKS * 0.08)
        self.silence_blocks = max(5, int(_silence_secs / 0.08))
        self.no_speech_blocks = self.silence_blocks
        self.local_wait_seconds = self._read_float_env("WAKE_LOCAL_WAIT_SECONDS", self.LOCAL_WAIT_SECONDS)
        self.ww_threshold = self._read_float_env("WAKE_WORD_THRESHOLD", self.WW_THRESHOLD)
        self.failed_wake_rearm_seconds = self._read_float_env(
            "WAKE_FAILED_REARM_SECONDS", self.FAILED_WAKE_REARM_SECONDS
        )
        self.wake_consecutive_blocks = max(
            1,
            int(self._read_float_env("WAKE_CONSECUTIVE_BLOCKS", self.WAKE_CONSECUTIVE_BLOCKS)),
        )
        self.wake_require_vad = self._read_bool_env("WAKE_REQUIRE_VAD", True)
        self.wake_vad_grace_blocks = max(
            0,
            int(self._read_float_env("WAKE_VAD_GRACE_BLOCKS", self.WAKE_VAD_GRACE_BLOCKS)),
        )
        self.wake_debug = self._read_bool_env("WAKE_DEBUG", False)
        # Voice commands take a few seconds. A recording that runs this long is
        # continuous conversation, so it is discarded instead of transcribed.
        _max_rec_secs = self._read_float_env("WAKE_MAX_RECORD_SECONDS", self.WAKE_MAX_RECORD_SECONDS)
        self.max_record_blocks = max(10, int(_max_rec_secs * 1000 / self.BLOCK_MS))

    @staticmethod
    def _read_float_env(name: str, default: float) -> float:
        try:
            return float(os.environ.get(name, default))
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _read_bool_env(name: str, default: bool) -> bool:
        raw = os.environ.get(name)
        if raw is None:
            return default
        return raw.strip().lower() in {"1", "true", "yes", "ja", "on"}

    # Called from the main thread after a command completes
    def extend_session(self, seconds: float | None = None):
        self._session_until = time.time() + (self.session_timeout if seconds is None else seconds)

    def end_session(self, rearm_seconds: float | None = None):
        self._session_until = 0.0
        self._busy = False
        self._wake_disabled_until = time.time() + (
            self.WAKE_REARM_SECONDS if rearm_seconds is None else rearm_seconds
        )

    def set_busy(self, busy: bool):
        self._busy = busy
        if not busy:
            pass  # session extension is handled by caller

    def _in_session(self) -> bool:
        return time.time() < self._session_until

    def stop(self):
        self.running = False

    @staticmethod
    def _play_ding():
        bell = "/usr/share/sounds/freedesktop/stereo/bell.oga"
        if os.path.exists(bell):
            subprocess.Popen(["paplay", bell],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def run(self):
        # --- import optional heavy deps inside the thread ---
        try:
            import numpy as np
            import sounddevice as sd
            import webrtcvad
        except ImportError as e:
            self.error_occurred.emit(
                f"Missing library: {e}. "
                "Install: pip install sounddevice webrtcvad-wheels openwakeword numpy"
            )
            return

        print(f"[WAKE] Loading wake-word model '{self.wake_word}'...")
        try:
            from openwakeword.model import Model
            from openwakeword.utils import download_models

            # Recent openWakeWord wheels do not bundle model assets. Keep the
            # downloaded ONNX models outside the virtual environment so that
            # rebuilding it (e.g. after a Python upgrade) does not lose them.
            _project_dir = config.PROJECT_DIR
            _models_dir = os.path.join(_project_dir, "models", "openwakeword")
            _model_path = os.path.join(_models_dir, f"{self.wake_word}.onnx")
            if not os.path.exists(_model_path):
                if os.path.isabs(self.wake_word) and os.path.exists(self.wake_word):
                    _model_path = self.wake_word
                else:
                    print(f"[WAKE] Downloading ONNX model assets to {_models_dir}...")
                    download_models(model_names=[self.wake_word], target_directory=_models_dir)

            oww = Model(
                wakeword_models=[_model_path],
                inference_framework="onnx",
                melspec_model_path=os.path.join(_models_dir, "melspectrogram.onnx"),
                embedding_model_path=os.path.join(_models_dir, "embedding_model.onnx"),
            )
        except Exception as e:
            self.error_occurred.emit(f"openWakeWord could not be loaded: {e}")
            return

        def _reset_wake_model():
            reset = getattr(oww, "reset", None)
            if callable(reset):
                try:
                    reset()
                except Exception:
                    pass

        vad = webrtcvad.Vad(3)  # aggressiveness 0-3; 3 = most aggressive (declares silence faster)

        import queue as _queue
        from collections import deque
        pre_roll = deque(maxlen=self.PRE_ROLL_BLOCKS)
        audio_q: _queue.Queue = _queue.Queue()

        def _audio_callback(indata, frames, time_info, status):
            audio_q.put(bytes(indata))

        try:
            stream = sd.RawInputStream(
                samplerate=self.DEVICE_RATE,
                channels=self.CHANNELS,
                dtype="int16",
                blocksize=self.BLOCK_SAMPLES,   # 3840 samples = 80 ms at 48kHz
                callback=_audio_callback,
            )
            stream.start()
        except Exception as e:
            self.error_occurred.emit(f"Microphone could not be opened: {e}")
            return

        recording    = False
        rec_blocks   = []
        silence_cnt  = 0
        speech_cnt   = 0
        onset_cnt    = 0
        cooldown_cnt = 0   # blocks to skip after wake-word (ding sound + echo)
        wake_hit_cnt = 0
        wake_reject_cnt = 0
        recent_speech_cnt = 0
        session_was_active = False

        vad_bytes = self.VAD_FRAME_SAMPLES * 2  # bytes per 30 ms VAD frame

        print(f"[WAKE] Ready. Say '{self.wake_word.replace('_v0.1', '')}' to start.")
        print(
            f"[WAKE] Microphone: {sd.query_devices(kind='input')['name']}  |  "
            f"Threshold: {self.ww_threshold}  |  Consecutive: {self.wake_consecutive_blocks}  |  "
            f"VAD gate: {'on' if self.wake_require_vad else 'off'}"
        )

        while self.running:
            try:
                block = audio_q.get(timeout=0.5)
            except _queue.Empty:
                continue

            # While AudioWorker is processing, drain mic silently
            if self._busy:
                pre_roll.clear()
                onset_cnt = 0
                wake_hit_cnt = 0
                wake_reject_cnt = 0
                recent_speech_cnt = 0
                continue

            # --- VAD: split 80 ms block into 30 ms sub-frames ---
            is_speech = False
            for i in range(0, len(block), vad_bytes):
                sub = block[i:i + vad_bytes]
                if len(sub) == vad_bytes:
                    try:
                        if vad.is_speech(sub, self.DEVICE_RATE):
                            is_speech = True
                            break
                    except Exception:
                        pass

            if is_speech:
                recent_speech_cnt = self.wake_vad_grace_blocks
            else:
                recent_speech_cnt = max(0, recent_speech_cnt - 1)

            # Session timeout, notify once.
            if session_was_active and not self._in_session() and not recording:
                self.session_expired.emit()
                session_was_active = False

            if not recording:
                pre_roll.append(block)
                in_session = self._in_session()

                # Wake-word check only while idle. During a follow-up session VAD
                # handles speech onset, otherwise false positives can ding-loop.
                ww_fired = False
                if not in_session and time.time() >= self._wake_disabled_until:
                    audio_np = np.frombuffer(block, dtype=np.int16)
                    try:
                        from scipy.signal import resample_poly
                        audio_16k = resample_poly(audio_np, 1, 3).astype(np.int16)
                        scores = oww.predict(audio_16k)
                        max_score = max(scores.values(), default=0.0)
                        above_threshold = max_score >= self.ww_threshold
                        speech_gate_open = (not self.wake_require_vad) or recent_speech_cnt > 0
                        if above_threshold and speech_gate_open:
                            wake_hit_cnt += 1
                            wake_reject_cnt = 0
                        elif above_threshold:
                            wake_hit_cnt = 0
                            wake_reject_cnt += 1
                            if self.wake_debug:
                                print(f"[WAKE] Ignored score {max_score:.2f} without VAD speech.")
                            if wake_reject_cnt >= self.wake_consecutive_blocks:
                                self.end_session(self.failed_wake_rearm_seconds)
                                _reset_wake_model()
                                wake_reject_cnt = 0
                        else:
                            wake_hit_cnt = 0
                            wake_reject_cnt = 0
                        ww_fired = wake_hit_cnt >= self.wake_consecutive_blocks
                    except Exception:
                        wake_hit_cnt = 0
                        wake_reject_cnt = 0
                else:
                    wake_hit_cnt = 0
                    wake_reject_cnt = 0

                # Session-mode speech onset
                if in_session:
                    session_was_active = True
                    onset_cnt = onset_cnt + 1 if is_speech else max(0, onset_cnt - 1)
                    session_trigger = onset_cnt >= self.ONSET_BLOCKS
                else:
                    onset_cnt = 0
                    session_trigger = False

                if ww_fired or session_trigger:
                    pause_media_for_voice()
                    if ww_fired:
                        self._play_ding()
                        _reset_wake_model()
                    self.wakeword_detected.emit()
                    recording    = True
                    rec_blocks   = []          # Start fresh, do not include "hey jarvis".
                    cooldown_cnt = 3 if ww_fired else 0  # skip ding/wake-word echo only
                    silence_cnt  = 0
                    speech_cnt   = 0
                    onset_cnt    = 0
                    wake_hit_cnt = 0
                    wake_reject_cnt = 0

            else:  # --- recording mode ---
                # Skip first few blocks so the ding sound isn't recorded
                if cooldown_cnt > 0:
                    cooldown_cnt -= 1
                    continue

                rec_blocks.append(block)
                if is_speech:
                    speech_cnt  += 1
                    silence_cnt  = 0
                else:
                    silence_cnt += 1

                ended     = silence_cnt >= self.silence_blocks and speech_cnt >= self.MIN_SPEECH_BLOCKS
                no_speech = silence_cnt >= self.no_speech_blocks and speech_cnt < self.MIN_SPEECH_BLOCKS
                too_long  = len(rec_blocks) >= self.max_record_blocks

                if ended or no_speech or too_long:
                    recording = False
                    if too_long:
                        # Continuous talk without a pause: not a command. Drop it
                        # and fall back to wake-word mode instead of executing.
                        print(f"[WAKE] Discarded {len(rec_blocks) * self.BLOCK_MS / 1000:.0f}s recording (conversation, not a command).")
                        rec_blocks  = []
                        speech_cnt  = 0
                        silence_cnt = 0
                        self.session_expired.emit()
                        self.end_session(self.failed_wake_rearm_seconds)
                        _reset_wake_model()
                        session_was_active = False
                        continue
                    if speech_cnt >= self.MIN_SPEECH_BLOCKS:
                        import wave
                        fd, wav_path = tempfile.mkstemp(suffix=".wav", prefix="ww_")
                        os.close(fd)
                        with wave.open(wav_path, "wb") as wf:
                            wf.setnchannels(self.CHANNELS)
                            wf.setsampwidth(2)
                            wf.setframerate(self.DEVICE_RATE)
                            wf.writeframes(b"".join(rec_blocks))
                        self._busy = True
                        self.audio_ready.emit(wav_path)
                    elif no_speech:
                        self.session_expired.emit()
                    rec_blocks  = []
                    speech_cnt  = 0
                    silence_cnt = 0
                    if no_speech:
                        self.end_session(self.failed_wake_rearm_seconds)
                        _reset_wake_model()
                        session_was_active = False

        stream.stop()
        stream.close()
