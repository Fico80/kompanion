// Render-only helpers. Keep user-provided values escaped at the boundary.

import { escapeHtml } from "./lib/html.js";

export function emptyState(message) {
    return `<div class="empty-history">${escapeHtml(message)}</div>`;
}

export function suggestionTile(suggestion) {
    const title = suggestion.app_name || suggestion.command;
    return `
        <div class="tile tile--suggestion" role="button" tabindex="0"
             data-command="${escapeHtml(suggestion.command)}" data-title="${escapeHtml(title)}">
            <span class="tile-title">${escapeHtml(title)}</span>
            <span class="tile-subtitle">${escapeHtml(suggestion.count)}× benutzt</span>
            <button class="tile-pin" data-pin type="button" title="Zu meinen Kacheln hinzufügen">📌</button>
        </div>
    `;
}

export function myTile(tile, index, editing, total) {
    const controls = editing ? `
        <span class="tile-edit-bar">
            <button type="button" data-tile-action="left" title="Nach oben" ${index === 0 ? "disabled" : ""}>↑</button>
            <button type="button" data-tile-action="right" title="Nach unten" ${index === total - 1 ? "disabled" : ""}>↓</button>
            <button type="button" data-tile-action="edit" title="Bearbeiten">✎</button>
            <button type="button" data-tile-action="delete" title="Löschen" class="danger">×</button>
        </span>` : "";
    return `
        <div class="tile ${editing ? "tile--editing" : ""}" role="button" tabindex="0"
             data-tile-index="${index}" title="${escapeHtml(tile.command)}">
            <span class="tile-title">${escapeHtml(tile.title)}</span>
            <span class="tile-subtitle">${escapeHtml(tile.subtitle || tile.command)}</span>
            ${controls}
        </div>
    `;
}

export function taskItem(task, { deletable = false, readOnly = false } = {}) {
    const due = task.due_label
        ? `<span class="task-due ${task.due_label === "überfällig" ? "is-overdue" : ""}">${escapeHtml(task.due_label)}</span>`
        : "";
    const google = task.source === "google";
    const badge = google
        ? `<span class="task-source" title="Google Aufgaben · ${escapeHtml(task.list || "")}">G</span>` : "";
    const check = readOnly
        ? '<span class="task-check is-readonly" title="Zum Abhaken den Kalender neu verbinden"></span>'
        : '<button class="task-check" data-done type="button" title="Erledigt"></button>';
    return `
        <li class="task-item" data-task-id="${escapeHtml(task.id)}" data-source="${google ? "google" : "local"}"
            ${google ? `data-list="${escapeHtml(task.list_id)}"` : ""}>
            ${check}
            <span class="task-text">${escapeHtml(task.text)}</span>
            ${badge}${due}
            ${deletable && !readOnly ? `<button class="log-delete-btn" type="button" data-delete-task title="Löschen">&times;</button>` : ""}
        </li>
    `;
}

export function noteListItem(note, active) {
    const date = (note.modified ?? "").replace("T", " ");
    return `
        <button class="note-item ${active ? "active" : ""}" data-note="${escapeHtml(note.name)}" type="button">
            <span class="note-item-title">${escapeHtml(note.title)}</span>
            <span class="note-item-date">${escapeHtml(date)}</span>
            <span class="note-item-preview">${escapeHtml(note.preview)}</span>
        </button>
    `;
}

export function stageBadge(stage, action) {
    if (!stage || !action) return "";
    return `<span class="stage-badge">${escapeHtml(stage)} &rarr; ${escapeHtml(action)}</span>`;
}

export function statusBadge(isSuccess) {
    const state = isSuccess ? "success" : "error";
    const label = isSuccess ? "&check;" : "&times;";
    return `<span class="history-status-badge ${state}">${label}</span>`;
}

export function logRow(log) {
    const time = (log.ts ?? "").replace("T", " ").slice(0, 19);
    // What the parser understood, e.g. "Firefox" or "+10%".
    const understood = [log.app_name, log.target]
        .filter(Boolean)
        .filter((v, i, all) => all.findIndex(x => String(x).toLowerCase() === String(v).toLowerCase()) === i)
        .join(" · ");

    return `
        <div class="log-item ${log.success ? "" : "log-error"}" data-id="${log.id}">
            <div class="log-main">
                <span class="log-text" title="${escapeHtml(log.raw_text ?? "")}">${escapeHtml(log.raw_text ?? "-")}</span>
                <div class="log-meta">
                    <span class="log-time">${escapeHtml(time)}</span>
                    ${stageBadge(log.stage, log.action)}
                    ${understood ? `<span class="log-understood">${escapeHtml(understood)}</span>` : ""}
                </div>
            </div>
            <div class="log-controls">
                ${statusBadge(log.success)}
                <button class="log-delete-btn log-rerun-btn" data-rerun="${log.id}" title="Nochmal ausführen">&#8635;</button>
                <button class="log-delete-btn" data-id="${log.id}" title="Löschen">&times;</button>
            </div>
        </div>
    `;
}

// -- Overview widgets -------------------------------------------------

const TIME_FMT = { hour: "2-digit", minute: "2-digit" };
const LOCALE = "de-AT";

const SAFE_COLOR = /^#[0-9a-f]{3,8}$/i;

export function agendaDay(label, events) {
    const now = new Date();
    const rows = events.map(ev => {
        const start = new Date(ev.start);
        const end = ev.end ? new Date(ev.end) : null;
        const isNow = !ev.all_day && start <= now && end && end > now;
        let time = ev.all_day ? "ganztägig" : start.toLocaleTimeString(LOCALE, TIME_FMT);
        if (isNow) time = "jetzt";
        const color = SAFE_COLOR.test(ev.color || "") ? ` style="border-left-color:${ev.color}"` : "";
        const classes = isNow ? "agenda-event is-now" : "agenda-event";
        const meta = [ev.location, ev.calendar].filter(Boolean).join(" · ");
        return `
            <div class="${classes}"${color}>
                <span class="agenda-time">${escapeHtml(time)}</span>
                <span class="agenda-title">${escapeHtml(ev.summary)}</span>
                ${meta ? `<span class="agenda-location">${escapeHtml(meta)}</span>` : ""}
            </div>`;
    }).join("");
    return `
        <div class="agenda-day">
            <span class="agenda-day-label">${escapeHtml(label)}</span>
            ${rows}
        </div>`;
}

export function mailItem(mail) {
    const date = mail.date ? new Date(mail.date) : null;
    const today = date && date.toDateString() === new Date().toDateString();
    const when = !date ? "" : today
        ? date.toLocaleTimeString(LOCALE, TIME_FMT)
        : date.toLocaleDateString(LOCALE, { day: "numeric", month: "short" });
    return `
        <button class="mail-item" type="button" data-open-mail="${escapeHtml(mail.uid)}" title="Mail öffnen">
            <span class="mail-from">${escapeHtml(mail.from)}</span>
            <span class="mail-date">${escapeHtml(when)}</span>
            <span class="mail-subject">${escapeHtml(mail.subject)}</span>
        </button>`;
}
