// Top bar: connection + CPU/RAM at a glance; click opens details with GPU, disk,
// temperatures, network and processes.

import { fetchNetwork, fetchProcesses, fetchSystem } from "../api.js";
import { uptime } from "../lib/format.js";
import { escapeHtml } from "../lib/html.js";

const HIGH = 85;

const svg = (path) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
    stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${path}</svg>`;
const NET_ICON = {
    ethernet: svg('<rect x="3" y="3" width="18" height="12" rx="2"/><path d="M8 15v3M16 15v3M12 15v6M7 7v4M10 7v4M14 7v4M17 7v4"/>'),
    wifi: svg('<path d="M5 12.5a10 10 0 0 1 14 0M8.5 16a5 5 0 0 1 7 0M2 9a15 15 0 0 1 20 0"/><circle cx="12" cy="19.5" r="0.8"/>'),
    offline: svg('<path d="m2 2 20 20"/><path d="M8.5 16a5 5 0 0 1 7 0M5 12.5a10 10 0 0 1 5-2.8M14.5 9.9a10 10 0 0 1 4.5 2.6"/><circle cx="12" cy="19.5" r="0.8"/>'),
};
const NET_STATE = { limited: "Eingeschränkt", portal: "Anmeldung nötig", none: "Offline" };

/** Bytes/s (or bytes) in decimal units: 950 B, 43 kB, 2.1 MB. */
function bytes(n, perSecond = true) {
    const units = ["B", "kB", "MB", "GB", "TB"];
    let i = 0;
    while (n >= 1000 && i < units.length - 1) { n /= 1000; i++; }
    const value = i >= 2 && n < 10 ? n.toFixed(1) : Math.round(n);
    return `${value} ${units[i]}${perSecond ? "/s" : ""}`;
}

function netPill(net) {
    if (!net) return "";
    const problem = !net.online || NET_STATE[net.state];
    const icon = net.online ? NET_ICON[net.type] || NET_ICON.ethernet : NET_ICON.offline;
    const text = problem ? NET_STATE[net.state] || "Offline" : `↓ ${bytes(net.down)}`;
    return `<span class="sys-pill sys-pill--net ${problem ? "is-high" : ""}">${icon}<em>${text}</em></span>`;
}

function netTitle(net) {
    if (!net) return "";
    if (!net.online) return "Keine Internetverbindung";
    const kind = net.type === "wifi" ? `WLAN${net.ssid ? ` ${net.ssid}` : ""}` : "LAN";
    return `${kind}: ↓ ${bytes(net.down)} ↑ ${bytes(net.up)}${NET_STATE[net.state] ? ` (${NET_STATE[net.state]})` : ""}`;
}

function netSection(n) {
    const kind = !n.iface ? "–" : n.type === "wifi"
        ? `WLAN${n.ssid ? ` · ${escapeHtml(n.ssid)}` : ""}${n.signal != null ? ` · ${n.signal}%` : ""}`
        : `LAN${n.link_mbps ? ` · ${n.link_mbps >= 1000 ? `${n.link_mbps / 1000} Gbit/s` : `${n.link_mbps} Mbit/s`}` : ""}`;
    const status = n.online && !NET_STATE[n.state] ? "Online" : (NET_STATE[n.state] || "Offline");
    const rows = [
        ["Status", `<span class="net-status ${n.online && !NET_STATE[n.state] ? "is-ok" : "is-bad"}">${status}</span>`],
        ["Verbindung", kind],
        ["Aktuell", `↓ ${bytes(n.down)} · ↑ ${bytes(n.up)}`],
        ["Ping", n.ping_ms != null ? `${n.ping_ms} ms` : "–"],
        ["IP", n.ip ? escapeHtml(n.ip) : "–"],
        ["Seit Start", n.total_down != null ? `↓ ${bytes(n.total_down, false)} · ↑ ${bytes(n.total_up, false)}` : "–"],
    ];
    return `
        <h4 class="sys-subhead">Netzwerk</h4>
        <dl class="net-list">${rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("")}</dl>`;
}

function gpuMeters(g) {
    if (!g) return "";
    const temp = g.temp != null ? ` · ${g.temp}°C` : "";
    const extra = [g.power != null ? `${g.power} W` : "", g.temp_hotspot != null ? `Hotspot ${g.temp_hotspot}°C` : "",
        g.fan_rpm != null ? (g.fan_rpm ? `Lüfter ${g.fan_rpm} U/min` : "Lüfter aus") : ""].filter(Boolean).join(" · ");
    return `
        ${meter("GPU", g.load, `${g.load}%${temp}`)}
        ${g.vram != null ? meter("VRAM", g.vram, `${g.vram_used} / ${g.vram_total} GB`) : ""}
        <p class="dash-hint sys-gpu-name">${escapeHtml(g.name)}${extra ? ` · ${extra}` : ""}</p>`;
}

function meter(name, pct, text) {
    return `
        <div class="meter ${pct >= HIGH ? "is-high" : ""}">
            <span class="meter-name">${name}</span>
            <div class="meter-bar"><div style="width:${Math.min(100, pct)}%"></div></div>
            <span class="meter-value">${escapeHtml(text)}</span>
        </div>`;
}

export default {
    id: "system",
    title: "System",
    mount: "#topbar-system",
    refreshMs: 4000,
    expandedRefreshMs: 3000,

    load: fetchSystem,

    render(ctx, s) {
        const pill = (label, pct) =>
            `<span class="sys-pill ${pct >= HIGH ? "is-high" : ""}"><span>${label}</span> ${pct}%</span>`;
        ctx.body.innerHTML = netPill(s.net) + pill("CPU", s.cpu) + pill("RAM", s.ram);
        ctx.root.title = [netTitle(s.net), `CPU ${s.cpu}% · RAM ${s.ram_used}/${s.ram_total} GB`]
            .filter(Boolean).join(" · ") + " — Klicken für Details";
    },

    async renderExpanded(el) {
        const [s, procs, net] = await Promise.all([fetchSystem(), fetchProcesses(10), fetchNetwork()]);
        const temp = s.cpu_temp != null ? ` · ${s.cpu_temp}°C` : "";
        el.innerHTML = `
            <div class="sys-expanded">
                <div class="sys-meters">
                    ${meter("CPU", s.cpu, `${s.cpu}%${temp}`)}
                    ${meter("RAM", s.ram, `${s.ram_used} / ${s.ram_total} GB`)}
                    ${gpuMeters(s.gpu)}
                    ${meter("Disk", s.disk, `${s.disk_used} / ${s.disk_total} GB`)}
                    <p class="dash-hint">Läuft seit ${uptime(s.uptime)}</p>
                    ${netSection(net)}
                </div>
                <table class="proc-table">
                    <thead><tr><th>Prozess</th><th>CPU</th><th>RAM</th></tr></thead>
                    <tbody>${procs.map(p => `
                        <tr><td>${escapeHtml(p.name)}</td><td>${p.cpu}%</td><td>${p.ram_mb} MB</td></tr>`).join("")}
                    </tbody>
                </table>
            </div>`;
    },
};
