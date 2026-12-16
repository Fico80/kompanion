from shared.i18n import lang

from . import store


def execute(parsed: dict) -> dict | None:
    action = parsed.get("action")
    de = lang(parsed) == "de"

    if action in ("habit_check", "habit_uncheck"):
        done = action == "habit_check"
        store.set_done(int(parsed["habit_id"]), done)
        habit = next((h for h in store.list_habits() if h["id"] == parsed["habit_id"]), None)
        name = parsed.get("target") or "?"
        if not done:
            return {"success": True, "message": f"{name}: heute wieder offen." if de else f"{name}: unchecked for today."}
        streak = habit["streak"] if habit else 1
        fire = f" 🔥 {streak} Tage am Stück!" if streak > 1 else ""
        return {"success": True, "message": (f"{name} abgehakt.{fire}" if de else f"{name} checked.{fire}")}

    if action == "habit_query":
        habits = store.list_habits()
        if not habits:
            msg = ("Du hast noch keine Gewohnheiten. Leg sie im Dashboard an."
                   if de else "No habits yet. Add them in the dashboard.")
            return {"success": True, "message": msg}
        done = [h["name"] for h in habits if h["done_today"]]
        open_ = [h["name"] for h in habits if not h["done_today"]]
        if de:
            parts = []
            if done:
                parts.append("Erledigt: " + ", ".join(done))
            if open_:
                parts.append("Noch offen: " + ", ".join(open_))
            msg = ". ".join(parts) + "."
        else:
            msg = f"Done: {', '.join(done) or '–'}. Open: {', '.join(open_) or '–'}."
        return {"success": True, "message": msg}
    return None
