import os

import requests
from shared.i18n import lang


def _default_location() -> str:
    """Fixed location from .env (e.g. "Donaustadt,Wien"); empty = wttr.in IP lookup."""
    return os.environ.get("WEATHER_LOCATION", "").strip()


def _local_desc(cond: dict, response_lang: str) -> str:
    """wttr.in ships translations as lang_<code> when called with &lang=."""
    if response_lang == "de":
        translated = (cond.get("lang_de") or [{}])[0].get("value")
        if translated:
            return translated
    raw = cond["weatherDesc"][0]["value"]
    return _WEATHER_DESC_DE.get(raw, raw) if response_lang == "de" else raw


_WEATHER_DESC_DE = {
    "Sunny": "☀️ Sonnig",
    "Clear": "🌙 Klar",
    "Partly cloudy": "⛅ Teilweise bewölkt",
    "Cloudy": "☁️ Bewölkt",
    "Overcast": "☁️ Bedeckt",
    "Mist": "🌫️ Neblig",
    "Fog": "🌫️ Nebel",
    "Light rain": "🌦️ Leichter Regen",
    "Moderate rain": "🌧️ Regen",
    "Heavy rain": "🌧️ Starker Regen",
    "Light snow": "🌨️ Leichter Schnee",
    "Moderate snow": "❄️ Schnee",
    "Heavy snow": "❄️ Starker Schnee",
    "Thundery outbreaks possible": "⛈️ Gewitter möglich",
    "Blizzard": "🌨️ Schneesturm",
    "Patchy rain possible": "🌦️ Vereinzelt Regen",
    "Patchy snow possible": "🌨️ Vereinzelt Schnee",
}


def _day_label(day: str | None, response_lang: str) -> str:
    if day == "day_after_tomorrow":
        return "übermorgen" if response_lang == "de" else "the day after tomorrow"
    if day == "tomorrow":
        return "morgen" if response_lang == "de" else "tomorrow"
    return "heute" if response_lang == "de" else "today"


def _forecast_desc(day_data: dict) -> str:
    hourly = day_data.get("hourly") or []
    if hourly:
        noon = hourly[min(4, len(hourly) - 1)]
        return noon.get("weatherDesc", [{}])[0].get("value", "")
    return ""


_summary_cache: dict = {"at": 0.0, "data": None}
_SUMMARY_TTL = 600  # wttr.in updates slowly; avoid hitting it on every page load


def get_weather_summary(response_lang: str = "en") -> dict:
    """Structured current weather for the dashboard card (cached for 10 minutes)."""
    import time
    if _summary_cache["data"] and time.time() - _summary_cache["at"] < _SUMMARY_TTL:
        return _summary_cache["data"]
    wttr_lang = "de" if response_lang == "de" else "en"
    from urllib.parse import quote
    location = quote(_default_location())
    resp = requests.get(f"https://wttr.in/{location}?format=j1&lang={wttr_lang}", timeout=6,
                        headers={"User-Agent": "kompanion/1.0"})
    resp.raise_for_status()
    data = resp.json()
    cur = data["current_condition"][0]
    today = data["weather"][0]
    area = data.get("nearest_area", [{}])[0]
    summary = {
        "city": os.environ.get("WEATHER_NAME", "").strip() or area.get("areaName", [{}])[0].get("value", ""),
        "temp": int(cur["temp_C"]),
        "feels_like": int(cur["FeelsLikeC"]),
        "description": _local_desc(cur, response_lang),
        "min": int(today["mintempC"]),
        "max": int(today["maxtempC"]),
        "humidity": int(cur["humidity"]),
        "wind": int(cur["windspeedKmph"]),
    }
    _summary_cache.update(at=time.time(), data=summary)
    return summary


def query_weather(city: str | None, aspect: str | None = None,
                  response_lang: str = "en", day: str | None = "today") -> dict:
    location = city.strip() if city else _default_location()
    wttr_lang = "de" if response_lang == "de" else "en"
    url = f"https://wttr.in/{location}?format=j1&lang={wttr_lang}"
    try:
        resp = requests.get(url, timeout=6, headers={"User-Agent": "kompanion/1.0"})
        resp.raise_for_status()
        data = resp.json()

        cur = data["current_condition"][0]
        temp = cur["temp_C"]
        feels = cur["FeelsLikeC"]
        humidity = cur["humidity"]
        wind = cur["windspeedKmph"]
        desc_raw = cur["weatherDesc"][0]["value"]
        desc = _local_desc(cur, response_lang)

        requested_day_index = 2 if day == "day_after_tomorrow" else 1 if day == "tomorrow" else 0
        day_index = requested_day_index if len(data.get("weather", [])) > requested_day_index else 0
        forecast = data["weather"][day_index]
        t_min = forecast["mintempC"]
        t_max = forecast["maxtempC"]
        avg_temp = forecast.get("avgtempC", temp)
        hourly = forecast.get("hourly") or []
        noon = hourly[min(4, len(hourly) - 1)] if hourly else None
        forecast_desc = _local_desc(noon, response_lang) if noon and noon.get("weatherDesc") else desc
        day_word = _day_label(day, response_lang)

        area = data.get("nearest_area", [{}])[0]
        city_name = area.get("areaName", [{}])[0].get("value", location or ("Aktueller Standort" if response_lang == "de" else "Current location"))
        if not city and os.environ.get("WEATHER_NAME", "").strip():
            city_name = os.environ["WEATHER_NAME"].strip()

        if day in ("tomorrow", "day_after_tomorrow"):
            if aspect == "temperature":
                msg = f"{city_name}: {day_word} etwa {avg_temp}°C · {forecast_desc}" if response_lang == "de" else f"{city_name}: about {avg_temp}°C {day_word} · {forecast_desc}"
            elif aspect == "max_temp":
                msg = f"{city_name}: Höchsttemperatur {day_word} {t_max}°C" if response_lang == "de" else f"{city_name}: {day_word}'s high is {t_max}°C"
            elif aspect == "min_temp":
                msg = f"{city_name}: Tiefsttemperatur {day_word} {t_min}°C" if response_lang == "de" else f"{city_name}: {day_word}'s low is {t_min}°C"
            elif aspect in ("rain", "snow"):
                msg = f"{city_name}: {day_word} {forecast_desc} · Min {t_min}° / Max {t_max}°" if response_lang == "de" else f"{city_name}: {forecast_desc} {day_word} · Low {t_min}° / High {t_max}°"
            else:
                msg = (
                    f"{city_name}: {day_word} {forecast_desc}, etwa {avg_temp}°C · Min {t_min}° / Max {t_max}°"
                    if response_lang == "de"
                    else f"{city_name}: {forecast_desc} {day_word}, about {avg_temp}°C · Low {t_min}° / High {t_max}°"
                )
        elif aspect == "temperature":
            msg = f"{city_name}: {temp}°C (fühlt sich an wie {feels}°C) · {desc}" if response_lang == "de" else f"{city_name}: {temp}°C (feels like {feels}°C) · {desc}"
        elif aspect == "max_temp":
            msg = f"{city_name}: Höchsttemperatur heute {t_max}°C" if response_lang == "de" else f"{city_name}: today's high is {t_max}°C"
        elif aspect == "min_temp":
            msg = f"{city_name}: Tiefsttemperatur heute {t_min}°C" if response_lang == "de" else f"{city_name}: today's low is {t_min}°C"
        elif aspect == "wind":
            msg = f"{city_name}: Wind {wind} km/h"
        elif aspect == "humidity":
            msg = f"{city_name}: Luftfeuchtigkeit {humidity}%" if response_lang == "de" else f"{city_name}: humidity {humidity}%"
        elif aspect in ("rain", "snow"):
            msg = f"{city_name}: {desc} · Min {t_min}° / Max {t_max}°"
        else:
            if response_lang == "de":
                msg = (
                    f"{city_name}: {desc}, {temp}°C (fühlt sich an wie {feels}°C) · "
                    f"Min {t_min}° / Max {t_max}° · "
                    f"Luftfeuchtigkeit {humidity}% · Wind {wind} km/h"
                )
            else:
                msg = (
                    f"{city_name}: {desc}, {temp}°C (feels like {feels}°C) · "
                    f"Min {t_min}° / Max {t_max}° · "
                    f"Humidity {humidity}% · Wind {wind} km/h"
                )
        return {"success": True, "message": msg}

    except requests.exceptions.Timeout:
        msg = "Wetter-API antwortet nicht." if response_lang == "de" else "Weather API is not responding."
        return {"success": False, "message": msg}
    except Exception as e:
        msg = f"Wetterfehler: {e}" if response_lang == "de" else f"Weather error: {e}"
        return {"success": False, "message": msg}


def execute(parsed: dict) -> dict | None:
    if parsed.get("action") == "query_weather":
        return query_weather(parsed.get("target"), parsed.get("weather_aspect"), lang(parsed), parsed.get("weather_day"))
    return None
