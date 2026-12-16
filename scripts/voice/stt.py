"""Speech-to-text: local whisper.cpp or an OpenAI-compatible cloud endpoint."""
import os

import requests


def transcribe(audio_path):
    whisper_url = os.environ.get("WHISPER_BASE_URL", "").rstrip("/")
    stt_key = os.environ.get("STT_API_KEY", "")
    language = os.environ.get("WHISPER_LANGUAGE", "en")

    if whisper_url:
        is_local = "127.0.0.1" in whisper_url or "localhost" in whisper_url
        if is_local:
            url = whisper_url + "/inference"
            headers = {}
            model = "whisper-1"
        else:
            url = whisper_url + "/v1/audio/transcriptions"
            headers = {"Authorization": f"Bearer {stt_key}"} if stt_key else {}
            model = os.environ.get("STT_MODEL", "whisper-large-v3-turbo")
        timeout = 60 if is_local else 15
    else:
        stt_base = os.environ.get("STT_BASE_URL", "").rstrip("/")
        url = (stt_base + "/audio/transcriptions") if stt_base else ""
        if not url:
            return ""
        headers = {"Authorization": f"Bearer {stt_key}"} if stt_key else {}
        model = os.environ.get("STT_MODEL", "whisper-large-v3-turbo")
        timeout = 15

    with open(audio_path, "rb") as f:
        resp = requests.post(
            url,
            headers=headers,
            files={"file": ("recording.wav", f, "audio/wav")},
            data={"model": model, "language": language, "response_format": "json"},
            timeout=timeout,
        )
    resp.raise_for_status()
    return resp.json().get("text", "").strip()
