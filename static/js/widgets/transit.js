// Wiener Linien departures for the stops in config/transit.json (refreshes every 30 s).

import { fetchTransit } from "../api.js";
import { escapeHtml } from "../lib/html.js";
import { emptyState } from "../templates.js";

// Official line colours for U-Bahn; trams/buses use the type colour.
const U_COLORS = { U1: "#e3000f", U2: "#a862a4", U3: "#eb6a0b", U4: "#1fa22e", U5: "#63318a", U6: "#9d6930" };
const TYPE_COLORS = { ptTram: "#c4161c", ptBusCity: "#0a5a9c", ptBusNight: "#0a2d5c" };

function badge(line) {
    const color = U_COLORS[line.line] || TYPE_COLORS[line.type] || "#475569";
    return `<span class="line-badge" style="background:${color}">${escapeHtml(line.line)}</span>`;
}

function minutes(deps, max) {
    if (!deps.length) return '<span class="dep-none">–</span>';
    return deps.slice(0, max).map((m, i) =>
        `<span class="dep ${i === 0 ? "dep-next" : ""} ${m <= 1 ? "dep-now" : ""}">${m === 0 ? "jetzt" : `${m}′`}</span>`).join("");
}

function html(data, expanded) {
    if (!data.configured) return emptyState("Keine Haltestellen in config/transit.json.");
    if (data.error) return emptyState("Wiener Linien nicht erreichbar.");
    const stops = data.stops.map(stop => `
        <div class="transit-stop">
            <span class="agenda-day-label">${escapeHtml(stop.name)}</span>
            ${stop.lines.map(l => `
                <div class="transit-line">
                    ${badge(l)}
                    <span class="transit-towards">${escapeHtml(l.towards)}</span>
                    <span class="transit-deps">${minutes(l.departures, expanded ? 4 : 3)}</span>
                </div>`).join("") || emptyState("Keine Abfahrten.")}
        </div>`).join("");
    const disruptions = expanded && data.disruptions.length ? `
        <div class="transit-disruptions">
            ${data.disruptions.map(d => `<p><strong>⚠ ${escapeHtml(d.title)}</strong><br>${escapeHtml(d.description || "")}</p>`).join("")}
        </div>` : "";
    return stops + disruptions;
}

export default {
    id: "transit",
    title: "Öffis",
    zone: "today",
    refreshMs: 30_000,
    expandedRefreshMs: 30_000,

    load: fetchTransit,

    render(ctx, data) {
        ctx.setMeta(data.disruptions?.length ? `<span class="transit-warn" title="Störung">⚠ Störung</span>` : "");
        ctx.body.innerHTML = html(data, false);
    },

    async renderExpanded(el) {
        el.innerHTML = html(await fetchTransit(), true);
    },
};
