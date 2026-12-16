"""Habit tracker storage (tables live in the shared memory.db, created on first use)."""
import threading
from datetime import date, timedelta

import memory

_schema_ready = False
_schema_lock = threading.Lock()
MAX_NAME = 40


def _ensure_schema() -> None:
    global _schema_ready
    if _schema_ready:
        return
    with _schema_lock, memory._conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS habits (
                id       INTEGER PRIMARY KEY AUTOINCREMENT,
                name     TEXT NOT NULL,
                icon     TEXT NOT NULL DEFAULT '',
                created  TEXT NOT NULL,
                position INTEGER NOT NULL DEFAULT 0,
                archived INTEGER NOT NULL DEFAULT 0
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS habit_checks (
                habit_id INTEGER NOT NULL,
                day      TEXT    NOT NULL,
                PRIMARY KEY (habit_id, day)
            )
        """)
        conn.commit()
    _schema_ready = True


def _streak(days_done: set[str], today: date) -> int:
    """Consecutive days up to today; an unchecked today doesn't break yesterday's streak."""
    day = today if today.isoformat() in days_done else today - timedelta(days=1)
    streak = 0
    while day.isoformat() in days_done:
        streak += 1
        day -= timedelta(days=1)
    return streak


def list_habits(today: date | None = None) -> list[dict]:
    _ensure_schema()
    today = today or date.today()
    week = [today - timedelta(days=i) for i in range(6, -1, -1)]   # oldest -> today
    since = (today - timedelta(days=400)).isoformat()
    with memory._conn() as conn:
        habits = conn.execute(
            "SELECT id, name, icon FROM habits WHERE archived = 0 ORDER BY position, id"
        ).fetchall()
        checks = conn.execute(
            "SELECT habit_id, day FROM habit_checks WHERE day >= ?", (since,)
        ).fetchall()
    done: dict[int, set[str]] = {}
    for habit_id, day in checks:
        done.setdefault(habit_id, set()).add(day)
    result = []
    for h in habits:
        days = done.get(h["id"], set())
        result.append({
            "id": h["id"],
            "name": h["name"],
            "icon": h["icon"],
            "done_today": today.isoformat() in days,
            "streak": _streak(days, today),
            "week": [{"day": d.isoformat(), "done": d.isoformat() in days} for d in week],
        })
    return result


def add_habit(name: str, icon: str = "") -> dict:
    _ensure_schema()
    name = name.strip()[:MAX_NAME]
    if not name:
        raise ValueError("empty habit name")
    with memory._conn() as conn:
        pos = conn.execute("SELECT COALESCE(MAX(position), 0) + 1 FROM habits").fetchone()[0]
        cur = conn.execute(
            "INSERT INTO habits (name, icon, created, position) VALUES (?, ?, ?, ?)",
            (name, icon.strip()[:4], date.today().isoformat(), pos),
        )
        conn.commit()
        return {"id": cur.lastrowid, "name": name}


def archive_habit(habit_id: int) -> bool:
    _ensure_schema()
    with memory._conn() as conn:
        cur = conn.execute("UPDATE habits SET archived = 1 WHERE id = ?", (habit_id,))
        conn.commit()
        return cur.rowcount > 0


def set_done(habit_id: int, done: bool, day: str | None = None) -> None:
    _ensure_schema()
    day = day or date.today().isoformat()
    with memory._conn() as conn:
        if done:
            conn.execute("INSERT OR IGNORE INTO habit_checks (habit_id, day) VALUES (?, ?)", (habit_id, day))
        else:
            conn.execute("DELETE FROM habit_checks WHERE habit_id = ? AND day = ?", (habit_id, day))
        conn.commit()


def find_habit(text: str) -> dict | None:
    """Habit whose name appears in `text` (longest name wins, case-insensitive)."""
    text_l = text.lower()
    matches = [h for h in list_habits() if h["name"].lower() in text_l]
    return max(matches, key=lambda h: len(h["name"])) if matches else None
