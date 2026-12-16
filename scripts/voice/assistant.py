"""Sends a recognised command to the backend (/api/execute) and decides what to speak."""
import requests

from .config import ASSISTANT_URL


def execute_command(text):
    # LLM-backed answers (mail/notes summaries) can take a while on a local model.
    resp = requests.post(ASSISTANT_URL, json={"command": text, "source": "voice"}, timeout=90)
    resp.raise_for_status()
    return resp.json()


# Actions that should be spoken aloud (query responses, not "open Firefox" etc.)
_SPEAK_ACTIONS = {"query_calendar", "query_weather", "query_system", "query_spotify", "save_note", "append_note", "clipboard_task", "query_shortcut_suggestions", "save_shortcut_sequence", "search_files", "select_item", "needs_clarification", "undo", "close_all_windows", "confirm", "add_task", "query_tasks", "complete_task", "query_notes", "voice_recall", "screen_query", "query_mail", "read_mail", "focus_status", "habit_query", "query_transit", "timer_query"}
