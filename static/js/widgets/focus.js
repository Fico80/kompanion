// Focus timer (Pomodoro, notifications muted during focus) + running timers.

import { cancelTimer, fetchFocus, fetchTimers, startFocus, stopFocus } from "../api.js";
import { clock } from "../lib/format.js";
import { escapeHtml } from "../lib/html.js";

async function load() {
    const [focus, timers] = await Promise.all([fetchFocus(), fetchTimers()]);
    return { focus, timers };
}

const PHASE_LABEL = { focus: "Fokus", break: "Pause" };

function focusHtml(f) {
    if (f.phase === "idle") {
        return `
            <div class="focus-idle">
                <button class="focus-start" type="button" data-focus-start="${f.focus_minutes}">▶ Fokus ${f.focus_minutes} Min</button>
                <button class="logs-filter-btn" type="button" data-focus-start="50">50 Min</button>
            </div>`;
    }
    return `
        <div class="focus-running is-${f.phase}">
            <span class="focus-phase">${PHASE_LABEL[f.phase]}${f.phase === "focus" ? " · 🔕 stumm" : ""}</span>
            <span class="focus-clock" data-ends="${f.ends_at}">${clock(f.remaining)}</span>
            <div class="timer-bar"><div class="focus-bar" style="width:0"></div></div>
            <button class="logs-filter-btn" type="button" data-focus-stop>■ Beenden</button>
        </div>`;
}

function timersHtml(timers) {
    const now = Date.now() / 1000;
    return timers.filter(t => t.ends_at > now).map(t => `
        <div class="timer-row">
            <span class="timer-remaining" data-ends="${t.ends_at}">${clock(t.ends_at - now)}</span>
            <span class="timer-label">${escapeHtml(t.label || "Timer")}</span>
            <button class="log-delete-btn" type="button" data-cancel-timer="${escapeHtml(t.id)}" title="Timer abbrechen">&times;</button>
        </div>`).join("");
}

export default {
    id: "focus",
    title: "Fokus & Timer",
    zone: "now",
    refreshMs: 15_000,
    refreshOn: ["command"],

    load,

    render(ctx, { focus, timers }) {
        ctx.setMeta(focus.rounds ? `🎯 ${focus.rounds} heute` : "");
        ctx.body.innerHTML = focusHtml(focus) + `<div class="timer-rows">${timersHtml(timers)}</div>`;
        this.tick(ctx, { focus, timers });
    },

    tick(ctx, { focus }) {
        const now = Date.now() / 1000;
        let expired = false;
        ctx.body.querySelectorAll("[data-ends]").forEach(el => {
            const left = Number(el.dataset.ends) - now;
            if (left <= 0) expired = true;
            el.textContent = clock(left);
        });
        const bar = ctx.body.querySelector(".focus-bar");
        if (bar && focus.duration) {
            bar.style.width = `${Math.min(100, (1 - (focus.ends_at - now) / focus.duration) * 100)}%`;
        }
        if (expired) ctx.reload();   // phase change or finished timer
    },

    bind(ctx) {
        ctx.body.addEventListener("click", async (e) => {
            const start = e.target.closest("[data-focus-start]");
            const stop = e.target.closest("[data-focus-stop]");
            const cancel = e.target.closest("[data-cancel-timer]");
            if (start) await startFocus(Number(start.dataset.focusStart));
            else if (stop) await stopFocus();
            else if (cancel) await cancelTimer(cancel.dataset.cancelTimer);
            else return;
            ctx.update(await load());
        });
    },
};
