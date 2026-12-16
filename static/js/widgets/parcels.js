// Parcels detected from shipping mails (status from the newest mail per parcel).
// Not a card of its own: shown as a section inside the Posteingang card (mail.js),
// only when something is on its way - so it takes no space when there's nothing.

import { timeOrDate } from "../lib/format.js";
import { escapeHtml } from "../lib/html.js";

const CARD_ROWS = 2;

function links(p) {
    const track = p.tracking_url
        ? `<a class="dash-link" href="${escapeHtml(p.tracking_url)}" target="_blank" rel="noopener noreferrer">Verfolgen ↗</a>` : "";
    return `${track}<button class="dash-link parcel-mail" type="button" data-open-mail="${escapeHtml(p.mail_uid)}" data-mail-account="${escapeHtml(p.mail_account || "main")}">Mail</button>`;
}

/** One compact line for the card: 📦 carrier · title · status · links. */
function rowHtml(p) {
    return `
        <div class="parcel-row is-${escapeHtml(p.status)}">
            <span class="parcel-carrier">${escapeHtml(p.carrier)}</span>
            <span class="parcel-title">${escapeHtml(p.title)}</span>
            <span class="parcel-status">${escapeHtml(p.status_label)}</span>
            <span class="parcel-links">${links(p)}</span>
        </div>`;
}

function fullHtml(p) {
    return `
        <div class="parcel is-${escapeHtml(p.status)}">
            <div class="parcel-head">
                <span class="parcel-carrier">${escapeHtml(p.carrier)}</span>
                <span class="parcel-status">${escapeHtml(p.status_label)}</span>
                <span class="mail-date">${escapeHtml(timeOrDate(p.date))}</span>
            </div>
            <span class="parcel-title">${escapeHtml(p.title)}</span>
            <div class="parcel-links">${links(p)}</div>
            ${p.history.length > 1 ? `
            <ol class="parcel-history">${[...p.history].reverse().map(h => `
                <li><span>${escapeHtml(timeOrDate(h.date))}</span> ${escapeHtml(h.status)} – ${escapeHtml(h.subject)}</li>`).join("")}
            </ol>` : ""}
        </div>`;
}

/** Parcels not yet delivered (for the meta badge). */
export const activeParcels = (data) => (data?.parcels || []).filter(p => p.status !== "delivered");

/** Section for the Posteingang card; "" when there is nothing to show. */
export function parcelsSection(data) {
    const parcels = data?.parcels || [];
    if (!parcels.length) return "";
    const more = parcels.length - CARD_ROWS;
    return `
        <div class="parcels-strip">
            <span class="dash-label">📦 Pakete</span>
            ${parcels.slice(0, CARD_ROWS).map(rowHtml).join("")}
            ${more > 0 ? `<button class="dash-link parcels-more" type="button" data-expand-mail>+${more} weitere</button>` : ""}
        </div>`;
}

/** Full parcel list for the Großansicht of the Posteingang. */
export function parcelsExpanded(data) {
    if (!data || !data.configured) return "";
    const warning = data.warning ? `<p class="parcel-warning" title="${escapeHtml(data.warning)}">⚠ Ein Postfach ist nicht erreichbar.</p>` : "";
    const error = data.error ? `<p class="parcel-warning">⚠ Pakete: ${escapeHtml(data.error)}</p>` : "";
    const list = (data.parcels || []).map(fullHtml).join("");
    return `
        <section class="parcels-expanded">
            <h3 class="dash-label">📦 Pakete</h3>
            ${error}${warning}
            ${list || '<p class="dash-hint">Keine Sendungen unterwegs.</p>'}
        </section>`;
}
