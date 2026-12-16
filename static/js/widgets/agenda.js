// Calendar agenda (events only; Google Tasks live in the Aufgaben card): compact = next few, expanded = 14 days.
// Top line "Als Nächstes": the next timed event with a live countdown (former separate card).

import { fetchCalendar } from "../api.js";
import { countdown, dayLabel, time } from "../lib/format.js";
import { escapeHtml } from "../lib/html.js";
import { agendaDay, emptyState } from "../templates.js";

const COMPACT_ITEMS = 4;

/** Events grouped by day label, sorted (all-day first within a day). */
function groupByDay(events) {
    const groups = new Map();
    for (const ev of events) {
        const start = ev.all_day ? new Date(`${String(ev.start).slice(0, 10)}T00:00:00`) : new Date(ev.start);
        const label = dayLabel(start);
        if (!groups.has(label)) groups.set(label, { first: start, items: [] });
        groups.get(label).items.push({ ...ev, start: ev.all_day ? start.toISOString() : ev.start });
    }
    return [...groups.entries()]
        .sort((a, b) => a[1].first - b[1].first)
        .map(([label, g]) => [label, g.items.sort((a, b) => (b.all_day - a.all_day) || (new Date(a.start) - new Date(b.start)))]);
}

function limit(groups, max) {
    const out = [];
    let left = max;
    for (const [label, items] of groups) {
        if (left <= 0) break;
        out.push([label, items.slice(0, left)]);
        left -= items.length;
    }
    return out;
}

/** Next (or running) timed event; all-day events are already at the top of the list. */
function nextEvent(events) {
    const now = Date.now();
    return (events || [])
        .filter(ev => !ev.all_day && new Date(ev.end || ev.start).getTime() > now)
        .sort((a, b) => new Date(a.start) - new Date(b.start))[0] || null;
}

function nextHtml(events) {
    const ev = nextEvent(events);
    if (!ev) return "";
    const when = dayLabel(ev.start) === "Heute" ? time(ev.start) : `${dayLabel(ev.start)}, ${time(ev.start)}`;
    return `
        <div class="agenda-next" title="${escapeHtml(ev.location || "")}">
            <span class="agenda-next-count">${escapeHtml(countdown(ev.start, ev.end))}</span>
            <span class="agenda-next-title">${escapeHtml(ev.summary)}</span>
            <span class="agenda-next-when">${escapeHtml(when)}</span>
        </div>`;
}

function html(data, maxItems) {
    if (!data.connected) {
        return `<p class="dash-hint">Google Kalender ist nicht verbunden.</p>
                <a class="connect-btn" href="${data.auth_url}" target="_blank" rel="noopener">Kalender verbinden</a>`;
    }
    if (data.error) return emptyState(`Kalender-Fehler: ${data.error}`);
    const groups = groupByDay(data.events);
    if (!groups.length) return emptyState("Keine Termine.");
    const shown = maxItems ? limit(groups, maxItems) : groups;
    return nextHtml(data.events) + `<div class="agenda">${shown.map(([label, items]) => agendaDay(label, items)).join("")}</div>`;
}

export default {
    id: "agenda",
    title: "Kalender",
    zone: "today",
    refreshMs: 5 * 60_000,

    load: () => fetchCalendar(7),

    render(ctx, data) {
        const total = data.events?.length || 0;
        ctx.setMeta(total > COMPACT_ITEMS ? `+${total - COMPACT_ITEMS} weitere` : "");
        ctx.body.innerHTML = html(data, COMPACT_ITEMS);
    },

    // Every second: keep the countdown current (and move on when the event has passed).
    tick(ctx, data) {
        const line = ctx.body.querySelector(".agenda-next");
        if (!data?.connected || data.error || (!line && !nextEvent(data.events))) return;
        const fresh = nextHtml(data.events);
        if (!fresh) return line?.remove();
        if (!line) return ctx.update(data);
        const tmp = document.createElement("div");
        tmp.innerHTML = fresh;
        if (tmp.firstElementChild.outerHTML !== line.outerHTML) line.replaceWith(tmp.firstElementChild);
    },

    async renderExpanded(el) {
        el.innerHTML = html(await fetchCalendar(14), 0);
    },
};
