// Inbox: newest unread mails (click opens the mail viewer) + parcels on their way
// (parcels.js section, only shown when there is one).

import { fetchMail, fetchParcels, markAllMailRead } from "../api.js";
import { setWebmailUrl } from "../mailViewer.js";
import { emptyState, mailItem } from "../templates.js";
import { showAlert } from "../ui.js";
import { activeParcels, parcelsExpanded, parcelsSection } from "./parcels.js";

let markingAll = false;

async function load() {
    // Parcels are cached for 10 min in the backend; a parcel error must not hide the mails.
    const [mail, parcels] = await Promise.all([fetchMail(), fetchParcels().catch(() => null)]);
    return { ...mail, parcels };
}

function mailHtml(data) {
    if (!data.configured) {
        return `<p class="dash-hint">Noch nicht eingerichtet. Trag deinen IMAP-Zugang in den
                Einstellungen ein (bei Gmail mit einem App-Passwort).</p>
                <button class="connect-btn" type="button" data-setup-mail>E-Mail einrichten</button>`;
    }
    if (data.error) return emptyState(`Mail-Fehler: ${data.error}`);
    const actions = data.unread > 0 ? `
        <div class="mail-actions">
            <button class="dash-input" type="button" data-mail-read-all ${markingAll ? "disabled" : ""}>Alle als gelesen markieren</button>
        </div>` : "";
    const messages = data.messages.length
        ? `<div class="mail-list">${data.messages.map(mailItem).join("")}</div>`
        : data.unread ? emptyState("Keine Mailvorschau verfügbar.") : emptyState("Keine ungelesenen Mails. 🎉");
    return actions + messages;
}

async function markInboxRead(ctx) {
    if (markingAll || !window.confirm("Alle ungelesenen Mails im Hauptposteingang als gelesen markieren?")) return;
    markingAll = true;
    document.querySelectorAll("[data-mail-read-all]").forEach(button => { button.disabled = true; });
    try {
        const { marked } = await markAllMailRead();
        showAlert("success", marked === 0 ? "Keine ungelesenen Mails mehr."
            : marked === 1 ? "1 Mail als gelesen markiert."
            : `${marked.toLocaleString("de-AT")} Mails als gelesen markiert.`);
    } catch (err) {
        showAlert("error", `Der Posteingang konnte nicht vollständig als gelesen markiert werden: ${err.message}`);
    } finally {
        const data = await load().catch(() => null);
        markingAll = false;
        if (data) {
            ctx.update(data);
        } else {
            document.querySelectorAll("[data-mail-read-all]").forEach(button => { button.disabled = false; });
            ctx.reload();
        }
    }
}

export default {
    id: "mail",
    title: "Posteingang",
    zone: "inbox",
    span: 2,
    refreshMs: 60_000,
    refreshOn: ["mail"],

    load,

    render(ctx, data) {
        setWebmailUrl(data.web_url);
        const today = data.unread_today ? `<span class="count-badge">${data.unread_today} heute</span>` : "";
        const total = data.configured && !data.error ? `${data.unread.toLocaleString("de-AT")} ungelesen` : "";
        const parcels = activeParcels(data.parcels).length;
        const parcelBadge = parcels ? `<span class="count-badge">📦 ${parcels}</span>` : "";
        ctx.setMeta(`${today} ${parcelBadge} <span>${total}</span>`);
        ctx.setActions(data.web_url
            ? `<a class="dash-link" href="${data.web_url}" target="_blank" rel="noopener noreferrer">Webmail ↗</a>` : "");
        ctx.body.innerHTML = parcelsSection(data.parcels) + mailHtml(data);
    },

    actions(container, ctx) {
        container.addEventListener("click", (e) => {
            if (e.target.closest("[data-expand-mail]")) ctx.expand();
            if (e.target.closest("[data-mail-read-all]")) markInboxRead(ctx);
        });
    },

    renderExpanded(el, data) {
        el.innerHTML = data ? parcelsExpanded(data.parcels) + mailHtml(data) : emptyState("Lädt …");
    },
};

// "E-Mail einrichten" jumps to the mail section of the settings.
document.addEventListener("click", (e) => {
    if (!e.target.closest("[data-setup-mail]")) return;
    document.querySelector('.tab-btn[data-tab="settings"]').click();
    document.querySelector("#expand-dialog")?.close();
    setTimeout(() => {
        const field = document.querySelector('[data-key="MAIL_IMAP_HOST"]');
        field.scrollIntoView({ behavior: "smooth", block: "center" });
        field.focus({ preventScroll: true });
    }, 150);
});
