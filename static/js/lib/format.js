// Shared German formatting helpers for dashboard widgets.

export const LOCALE = "de-AT";

export const time = (d) => new Date(d).toLocaleTimeString(LOCALE, { hour: "2-digit", minute: "2-digit" });

export const shortDate = (d) => new Date(d).toLocaleDateString(LOCALE, { day: "numeric", month: "short" });

export const longDate = (d) =>
    new Date(d).toLocaleDateString(LOCALE, { weekday: "long", day: "numeric", month: "long", year: "numeric" });

const isSameDay = (a, b) => a.toDateString() === b.toDateString();

/** "12:52" for today, else "13. Nov." */
export function timeOrDate(d) {
    const date = new Date(d);
    return isSameDay(date, new Date()) ? time(date) : shortDate(date);
}

/** "Heute" / "Morgen" / "Mittwoch, 18. Nov." for a date (Date or YYYY-MM-DD). */
export function dayLabel(d) {
    const day = typeof d === "string" && d.length === 10 ? new Date(`${d}T00:00:00`) : new Date(d);
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const start = new Date(day);
    start.setHours(0, 0, 0, 0);
    const diff = Math.round((start - today) / 86_400_000);
    if (diff <= 0) return "Heute";
    if (diff === 1) return "Morgen";
    return day.toLocaleDateString(LOCALE, { weekday: "long", day: "numeric", month: "short" });
}

/** mm:ss or h:mm:ss */
export function clock(seconds) {
    const s = Math.max(0, Math.ceil(seconds));
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const sec = String(s % 60).padStart(2, "0");
    return h ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
}

/** "in 2 Std 15 Min" / "in 5 Min" / "läuft gerade" relative to now. */
export function countdown(start, end) {
    const now = Date.now();
    const s = new Date(start).getTime();
    if (end && s <= now && new Date(end).getTime() > now) return "läuft gerade";
    const mins = Math.round((s - now) / 60_000);
    if (mins <= 0) return "jetzt";
    if (mins < 60) return `in ${mins} Min`;
    const h = Math.floor(mins / 60);
    if (h < 24) return `in ${h} Std ${mins % 60} Min`;
    const days = Math.round(h / 24);
    return days === 1 ? "morgen" : `in ${days} Tagen`;
}

export function uptime(seconds) {
    const d = Math.floor(seconds / 86400);
    const h = Math.floor((seconds % 86400) / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    return d ? `${d}d ${h}h` : h ? `${h}h ${m}m` : `${m}m`;
}
