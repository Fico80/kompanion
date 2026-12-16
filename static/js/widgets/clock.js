// Top bar: date and time (no card, no network).

import { LOCALE } from "../lib/format.js";

function paint(ctx) {
    const now = new Date();
    ctx.body.innerHTML = `
        <span class="topbar-date">${now.toLocaleDateString(LOCALE, { weekday: "short", day: "numeric", month: "long" })}</span>
        <span class="topbar-time">${now.toLocaleTimeString(LOCALE, { hour: "2-digit", minute: "2-digit" })}</span>`;
}

export default {
    id: "clock",
    title: "Uhr",
    mount: "#topbar-clock",
    refreshMs: 60 * 60_000,
    load: async () => ({}),
    render: (ctx) => paint(ctx),
    tick: (ctx) => paint(ctx),
};
