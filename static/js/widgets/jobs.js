// Job applications recognised from the main inbox (LinkedIn "sent to", company receipts,
// invitations, rejections). Card: what's current. Großansicht: everything, with history,
// status correction, archive and "not an application".

import { deleteJob, fetchJobs, scanJobs, updateJob } from "../api.js";
import { shortDate, timeOrDate } from "../lib/format.js";
import { escapeHtml } from "../lib/html.js";
import { emptyState } from "../templates.js";
import { showAlert } from "../ui.js";

const esc = escapeHtml;
const CARD_ROWS = 4;
const SEEN_KEY = "dashboard.jobs.seen-mails";
const FIRST_VISIT_MS = 2 * 24 * 60 * 60_000;
const visits = new WeakMap();
let seenInMemory = null;
const STATUS_OPTIONS = [
    ["applied", "Beworben"], ["received", "Eingang bestätigt"], ["review", "In Prüfung"], ["message", "Nachricht"],
    ["interview", "Gespräch"], ["rejected", "Absage"], ["offer", "Zusage"],
];
// What deserves attention first on the card.
const PRIORITY = { offer: 0, interview: 1, message: 2, review: 4, received: 5, applied: 6, rejected: 7 };
let scanTimer = null;

function seenMails() {
    try {
        const saved = JSON.parse(localStorage.getItem(SEEN_KEY));
        if (Array.isArray(saved)) return new Set(saved);
    } catch {
        // The dashboard also works in browsers that block persistent storage.
    }
    return seenInMemory;
}

function rememberMails(events) {
    const seen = seenMails() ?? new Set();
    events.forEach(({ mail }) => seen.add(mail.message_id));
    seenInMemory = seen;
    try {
        localStorage.setItem(SEEN_KEY, JSON.stringify([...seen]));
    } catch {
        // Keep the current browser tab's history if persistence is unavailable.
    }
}

function mailEvents(applications) {
    return applications.flatMap(app => app.history
        .filter(mail => mail.message_id)
        .map(mail => ({ app, mail })));
}

function newEvents(events, seen, cutoff = Date.now() - FIRST_VISIT_MS) {
    return events.filter(({ mail }) => seen ? !seen.has(mail.message_id) : Date.parse(mail.date) >= cutoff)
        .sort((a, b) => Date.parse(b.mail.date) - Date.parse(a.mail.date));
}

function newsHtml(events, firstVisit, scanning, error) {
    const title = firstVisit ? "Neue Bewegungen der letzten zwei Tage" : "Seit deinem letzten Besuch";
    if (!events.length) {
        return scanning || error ? "" : `<p class="dash-hint">${title} · keine neuen Bewerbungsmails</p>`;
    }
    return `
        <section class="job-section job-news">
            <h3>${title} <small>${events.length}</small></h3>
            <ul class="job-list">
                ${events.map(({ app, mail }) => `
                    <li class="job-news-event">
                        <div>
                            <strong>${esc(app.company)}</strong>
                            ${app.position ? `<span> · ${esc(app.position)}</span>` : ""}
                            <div>${esc(mail.status_label)} · ${esc(mail.subject)}</div>
                        </div>
                        <span>${esc(timeOrDate(mail.date))}</span>
                        ${mail.uid ? `<button class="dash-link" type="button" data-open-mail="${esc(mail.uid)}" data-mail-account="${esc(mail.account || "main")}">Mail</button>` : ""}
                    </li>`).join("")}
            </ul>
        </section>`;
}

function age(app) {
    const d = app.days_quiet;
    return d === 0 ? "heute" : d === 1 ? "gestern" : `${d} T`;
}

function sortForCard(apps) {
    const rank = a => (a.follow_up ? 3 : PRIORITY[a.status] ?? 9);
    return apps.filter(a => a.visible)
        .sort((a, b) => rank(a) - rank(b) || b.updated.localeCompare(a.updated));
}

function cardRow(app) {
    const label = app.follow_up ? "Nachfassen?" : app.status_label;
    const tip = [app.position, app.last_mail?.subject].filter(Boolean).join(" · ");
    return `
        <li class="job-row is-${esc(app.status)}${app.follow_up ? " is-follow-up" : ""}" title="${esc(tip)}">
            <span class="job-dot"></span>
            <span class="job-company">${esc(app.company)}</span>
            <span class="job-position">${esc(app.position || "")}</span>
            <span class="job-status">${esc(label)}</span>
            <span class="job-age">${esc(age(app))}</span>
        </li>`;
}

function scanningHint(data) {
    if (data.scanning) return '<p class="dash-hint">Durchsuche Postfach nach Bewerbungsmails …</p>';
    if (data.error) return `<p class="dash-hint job-error">Postfach nicht erreichbar: ${esc(data.error)}</p>`;
    return "";
}

function cardHtml(data) {
    if (!data.configured) return emptyState("E-Mail ist nicht eingerichtet.");
    const rows = sortForCard(data.applications);
    if (!rows.length) {
        return scanningHint(data) || emptyState(data.applications.length
            ? "Nichts Aktuelles. Ältere Bewerbungen in der Großansicht."
            : "Noch keine Bewerbungsmails gefunden.");
    }
    const more = rows.length - CARD_ROWS;
    return `
        <ul class="job-list">${rows.slice(0, CARD_ROWS).map(cardRow).join("")}</ul>
        ${more > 0 ? `<button class="dash-link job-more" type="button" data-job-expand>+${more} weitere</button>` : ""}`;
}

// -- Großansicht ------------------------------------------------------------------

function historyHtml(app) {
    if (!app.history.length) return "";
    return `
        <details class="job-history">
            <summary>${app.history.length} ${app.history.length === 1 ? "Mail" : "Mails"}</summary>
            <ol>${[...app.history].reverse().map(h => `
                <li>
                    <span class="job-history-date">${esc(timeOrDate(h.date))}</span>
                    <span class="job-history-status">${esc(h.status_label)}</span>
                    <span class="job-history-subject">${esc(h.subject)}</span>
                    ${h.uid ? `<button class="dash-link" type="button" data-open-mail="${esc(h.uid)}" data-mail-account="${esc(h.account || "main")}">Mail</button>` : ""}
                </li>`).join("")}
            </ol>
        </details>`;
}

function itemHtml(app) {
    const options = STATUS_OPTIONS.map(([value, label]) =>
        `<option value="${value}" ${value === app.status ? "selected" : ""}>${label}</option>`).join("");
    const since = app.created ? `seit ${shortDate(app.created)}` : "";
    const badge = app.follow_up ? `<span class="job-badge">Nachfassen? ${app.days_quiet} Tage ohne Antwort</span>`
        : app.stale ? `<span class="job-badge is-stale">Keine Antwort seit ${app.days_quiet} Tagen</span>` : "";
    return `
        <div class="job-item is-${esc(app.status)}" data-job-id="${app.id}">
            <div class="job-item-head">
                <span class="job-dot"></span>
                <div class="job-item-title">
                    <strong>${esc(app.company)}</strong>
                    <span>${esc(app.position || "Stelle unbekannt")}</span>
                </div>
                <select class="dash-input job-status-select" data-job-status title="Status korrigieren">${options}</select>
            </div>
            <div class="job-item-meta">
                <span>${esc(since)} · zuletzt ${esc(age(app))}</span>
                ${badge}
            </div>
            ${historyHtml(app)}
            <div class="job-item-actions">
                <button class="dash-link" type="button" data-job-archive="${app.archived ? "0" : "1"}">${app.archived ? "Wiederherstellen" : "Archivieren"}</button>
                <button class="dash-link job-remove" type="button" data-job-delete>Keine Bewerbung</button>
            </div>
        </div>`;
}

function section(title, apps, open = true) {
    if (!apps.length) return "";
    const body = apps.map(itemHtml).join("");
    return open
        ? `<section class="job-section"><h3>${esc(title)} <small>${apps.length}</small></h3>${body}</section>`
        : `<details class="job-section"><summary><h3>${esc(title)} <small>${apps.length}</small></h3></summary>${body}</details>`;
}

function expandedHtml(data, news, firstVisit) {
    if (!data.configured) return emptyState("E-Mail ist nicht eingerichtet.");
    const apps = data.applications;
    const closed = s => s === "rejected" || s === "offer";
    const active = apps.filter(a => !a.archived && !a.stale && !closed(a.status));
    const stale = apps.filter(a => !a.archived && a.stale);
    const done = apps.filter(a => !a.archived && closed(a.status));
    const archived = apps.filter(a => a.archived);
    const last = data.last_scan ? `Zuletzt geprüft: ${timeOrDate(data.last_scan)}` : "";
    return `
        <div class="job-toolbar">
            <span>${data.counts.open} offen · ${data.counts.interview} Gespräch · ${data.counts.rejected} Absagen</span>
            <span class="job-toolbar-right">${esc(last)}
                <button class="dash-input" type="button" data-job-scan>Jetzt prüfen</button>
                <button class="dash-input" type="button" data-job-rebuild title="Alle Bewerbungsmails mit den aktuellen Regeln neu auswerten. Deine Korrekturen bleiben erhalten.">Neu einlesen</button></span>
        </div>
        ${scanningHint(data)}
        ${newsHtml(news, firstVisit, data.scanning, data.error)}
        <p class="dash-hint">Erkannt aus deinem Hauptpostfach (LinkedIn, Bestätigungen und Antworten der Firmen). Falsch erkannt? Status im Auswahlfeld korrigieren.</p>
        ${section("Offen", active)}
        ${section("Keine Antwort", stale, false)}
        ${section("Abgeschlossen", done, false)}
        ${section("Archiviert", archived, false)}
        ${apps.length ? "" : emptyState("Noch keine Bewerbungsmails gefunden.")}`;
}

// -- Actions -------------------------------------------------------------------------

async function scanNow(ctx, rebuild = false) {
    try {
        await scanJobs(rebuild);
        showAlert("success", rebuild ? "Bewerbungsmails werden neu eingelesen …" : "Postfach wird geprüft …");
        pollWhileScanning(ctx, 0);
    } catch (err) {
        showAlert("error", `Prüfen fehlgeschlagen: ${err.message}`);
    }
}

/** Reload every few seconds until the background scan is done (first scan can take a minute). */
function pollWhileScanning(ctx, delay = 4000) {
    clearTimeout(scanTimer);
    scanTimer = setTimeout(async () => {
        const data = await fetchJobs().catch(() => null);
        if (!data) return;
        ctx.update(data);
        if (data.scanning) pollWhileScanning(ctx);
    }, delay);
}

function bindActions(container, ctx) {
    container.addEventListener("click", async e => {
        if (e.target.closest("[data-job-expand]")) return ctx.expand();
        if (e.target.closest("[data-job-scan]")) return scanNow(ctx);
        if (e.target.closest("[data-job-rebuild]")) {
            if (window.confirm("Alle Bewerbungsmails neu auswerten? Deine Korrekturen (Status, Archiv, entfernte Einträge) bleiben erhalten.")) scanNow(ctx, true);
            return;
        }
        const item = e.target.closest("[data-job-id]");
        if (!item) return;
        const id = Number(item.dataset.jobId);
        try {
            const archive = e.target.closest("[data-job-archive]");
            if (archive) {
                await updateJob(id, { archived: archive.dataset.jobArchive === "1" });
                ctx.update(await fetchJobs());
            } else if (e.target.closest("[data-job-delete]")) {
                if (!window.confirm("Diesen Eintrag entfernen? Die zugehörigen Mails werden nicht mehr als Bewerbung gezählt.")) return;
                await deleteJob(id);
                ctx.update(await fetchJobs());
            }
        } catch (err) {
            showAlert("error", `Aktion fehlgeschlagen: ${err.message}`);
        }
    });
    container.addEventListener("change", async e => {
        const select = e.target.closest("[data-job-status]");
        const item = e.target.closest("[data-job-id]");
        if (!select || !item) return;
        try {
            await updateJob(Number(item.dataset.jobId), { status: select.value });
            ctx.update(await fetchJobs());
        } catch (err) {
            showAlert("error", `Status konnte nicht gespeichert werden: ${err.message}`);
        }
    });
}

export default {
    id: "jobs",
    title: "Bewerbungen",
    zone: "now",
    span: 2,
    refreshMs: 5 * 60_000,
    refreshOn: ["mail", "show"],

    load: fetchJobs,

    render(ctx, data) {
        const counts = data.counts || {};
        const parts = [];
        const news = newEvents(mailEvents(data.applications), seenMails());
        if (news.length) parts.push(`${news.length} neu`);
        if (counts.interview) parts.push(`${counts.interview} Gespräch`);
        if (counts.open) parts.push(`${counts.open} offen`);
        ctx.setMeta(esc(parts.join(" · ")));
        ctx.setActions('<button class="card-expand" type="button" data-job-scan title="Postfach jetzt prüfen">↻</button>');
        ctx.body.innerHTML = `${news.length ? '<button class="dash-link job-more" type="button" data-job-expand>Neue Bewegungen ansehen</button>' : ""}${cardHtml(data)}`;
        // First scan runs in the background: keep reloading until it's done.
        if (data.scanning) pollWhileScanning(ctx);
    },

    actions: bindActions,     // card body and Großansicht

    bind(ctx) {
        // The ↻ button sits in the card header, outside the body.
        ctx.root.querySelector(".card-actions")?.addEventListener("click", e => {
            if (e.target.closest("[data-job-scan]")) scanNow(ctx);
        });
    },

    async renderExpanded(el, data, ctx) {
        if (!visits.has(el)) {
            visits.set(el, { seen: seenMails(), cutoff: Date.now() - FIRST_VISIT_MS });
            if (ctx) {
                try {
                    const fresh = await fetchJobs();
                    if (el.isConnected) ctx.update(fresh);
                    return;
                } catch (err) {
                    if (!data) throw err;
                }
            }
        }
        const visit = visits.get(el);
        data ??= await fetchJobs();
        if (!el.isConnected) return;
        // Keep open history/sections open across re-renders.
        const openIds = new Set([...el.querySelectorAll("details[open]")].map(d =>
            d.closest("[data-job-id]")?.dataset.jobId ?? d.querySelector("h3")?.textContent.trim()));
        const events = mailEvents(data.applications);
        el.innerHTML = expandedHtml(data, newEvents(events, visit.seen, visit.cutoff), visit.seen === null);
        if (data.configured && !data.scanning && !data.error) rememberMails(events);
        el.querySelectorAll("details").forEach(d => {
            const key = d.closest("[data-job-id]")?.dataset.jobId ?? d.querySelector("h3")?.textContent.trim();
            if (openIds.has(key)) d.open = true;
        });
    },
};
