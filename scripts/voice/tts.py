"""Text-to-speech: Piper voices with espeak-ng fallback."""
import os
import re
import subprocess
import tempfile

from .config import _env_float


def _clean_for_tts(text: str, response_lang: str = "en") -> str:
    """Convert structured result text into natural speech."""
    # 1. Unit conversions before emoji strip. Degree symbols live in the symbol range.
    if response_lang == "de":
        text = re.sub(r"(\d+(?:[.,]\d+)?)\s*°C", r"\1 Grad", text)
        text = re.sub(r"(\d+(?:[.,]\d+)?)\s*°", r"\1 Grad", text)
        text = re.sub(r"(\d+)\s*%", r"\1 Prozent", text)
    else:
        text = re.sub(r"(\d+(?:[.,]\d+)?)\s*°C", r"\1 degrees Celsius", text)
        text = re.sub(r"(\d+(?:[.,]\d+)?)\s*°", r"\1 degrees", text)
        text = re.sub(r"(\d+)\s*%", r"\1 percent", text)
    if response_lang == "de":
        text = re.sub(r"(\d+)\s*km/h", r"\1 Kilometer pro Stunde", text)
    else:
        text = re.sub(r"(\d+)\s*km/h", r"\1 kilometers per hour", text)
    text = re.sub(r"@\s*(\d+)\s*MHz", r"\1 Megahertz", text)
    text = re.sub(r"(\d+(?:[.,]\d+)?)\s*GB", r"\1 Gigabyte", text)

    # 2. Separators. Must run before emoji strip removes dashes and slashes.
    text = re.sub(r"\s*·\s*", ", ", text)
    text = re.sub(r"\s*—\s*", ", ", text)
    text = re.sub(r"\s*/\s*", ", ", text)

    # 3. Time format: "10:00" -> natural speech per language.
    def _time(m):
        h, mins = m.group(1), m.group(2)
        if response_lang == "de":
            return f"um {h} Uhr" if mins == "00" else f"um {h} Uhr {mins}"
        return f"at {h}" if mins == "00" else f"at {h} {mins}"
    text = re.sub(r"\b(\d{1,2}):(\d{2})\b", _time, text)

    # 4. Remove emojis and decoration. Keep letters, digits and punctuation.
    text = re.sub(r"[^\w\s.,!?:;äöüÄÖÜß\-\n]", " ", text)

    # 5. Abbreviations
    text = re.sub(r"\bMin\b", "Minimum", text)
    text = re.sub(r"\bMax\b", "Maximum", text)

    # 6. Newlines -> sentence breaks. Header colon plus dot -> single dot.
    text = re.sub(r"\n+", ". ", text)
    text = re.sub(r":\.", ".", text)

    # 7. Clean up spacing and punctuation
    text = re.sub(r"\s+,", ",", text)
    text = re.sub(r",\s*,", ",", text)
    text = re.sub(r"\.{2,}", ".", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


_piper_cache: dict = {}


def _load_piper_voice(model_path: str):
    if model_path not in _piper_cache:
        from piper.voice import PiperVoice
        _piper_cache[model_path] = PiperVoice.load(model_path)
    return _piper_cache[model_path]


def _piper_config():
    """Speed/expressiveness from .env; None values keep the voice's own defaults."""
    from piper import SynthesisConfig
    return SynthesisConfig(
        length_scale=_env_float("PIPER_LENGTH_SCALE"),
        noise_scale=_env_float("PIPER_NOISE_SCALE"),
        noise_w_scale=_env_float("PIPER_NOISE_W"),
    )


def speak(text: str, response_lang: str = "en"):
    """Speak text via Piper (local neural TTS). Falls back to espeak-ng."""
    lang = "de" if response_lang == "de" else "en"
    clean = _clean_for_tts(text, response_lang)
    if not clean:
        return

    # Piper: local neural TTS
    piper_model = os.path.expanduser(
        os.environ.get(f"PIPER_MODEL_{lang.upper()}") or os.environ.get("PIPER_MODEL", "")
    )
    if piper_model and os.path.exists(piper_model):
        try:
            import wave
            voice = _load_piper_voice(piper_model)
            fd, tmp = tempfile.mkstemp(suffix=".wav", prefix="tts_")
            os.close(fd)
            wav_file = wave.open(tmp, "wb")
            voice.synthesize_wav(clean, wav_file, syn_config=_piper_config())
            wav_file.close()
            subprocess.run(["paplay", tmp], timeout=60)
            os.remove(tmp)
            return
        except Exception:
            pass

    # espeak-ng: local fallback
    try:
        subprocess.run(["espeak-ng", "-v", lang, "-s", "145", clean], timeout=30)
    except Exception:
        pass
