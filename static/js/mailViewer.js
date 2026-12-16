// Mail viewer dialog: open a message from the dashboard (or a voice bubble),
// summarize it with the LLM, mark it as read.

import { fetchMailMessage, markMailRead, summarizeMail } from "./api.js";
import { qs, on } from "./lib/dom.js";
import { escapeHtml } from "./lib/html.js";
import { showAlert } from "./ui.js";

let current = null;       // message currently shown
let webUrl = "";

export function initMailViewer() {
    const dialog = qs("#mail-dialog");
    on(qs("#mail-close"), "click", () => dialog.close());
    on(dialog, "click", (e) => { if (e.target === dialog) dialog.close(); });
    on(qs("#mail-summarize"), "click", _summarize);
    on(qs("#mail-mark-read"), "click", _markRead);
    on(qs("#mail-load-images"), "click", () => _renderBody(true));

    // Any element with data-open-mail (dashboard list, voice bubble) opens the viewer.
    on(document, "click", (e) => {
        const el = e.target.closest("[data-open-mail]");
        if (!el) return;
        e.preventDefault();
        e.stopPropagation();
        openMail(el.dataset.openMail, el.dataset.mailAccount);
    });
}

export function setWebmailUrl(url) {
    webUrl = url || "";
}

export async function openMail(uid, account = "main") {
    const dialog = qs("#mail-dialog");
    current = null;
    qs("#mail-subject").textContent = "Lädt …";
    qs("#mail-from").textContent = "";
    qs("#mail-date").textContent = "";
    qs("#mail-summary").classList.add("hidden");
    qs("#mail-body").innerHTML = "";
    if (!dialog.open) dialog.showModal();

    try {
        current = await fetchMailMessage(uid, account);
    } catch (err) {
        qs("#mail-subject").textContent = "Mail konnte nicht geladen werden.";
        qs("#mail-from").textContent = err.message;
        return;
    }
    const date = current.date ? new Date(current.date) : null;
    qs("#mail-subject").textContent = current.subject;
    qs("#mail-from").textContent = current.from_addr && current.from_addr !== current.from
        ? `${current.from} <${current.from_addr}>` : current.from;
    qs("#mail-date").textContent = date
        ? date.toLocaleString("de-AT", { weekday: "short", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" })
        : "";
    qs("#mail-mark-read").disabled = current.seen;
    qs("#mail-mark-read").textContent = current.seen ? "✓ Gelesen" : "✓ Als gelesen markieren";
    const webmail = qs("#mail-webmail");
    // Each mailbox has its own webmail link (the parcel mailbox may be a different provider).
    const link = current.web_url ?? webUrl;
    webmail.classList.toggle("hidden", !link);
    if (link) webmail.href = link;
    _renderBody(false);
}

// -- Body ---------------------------------------------------------------

function _renderBody(allowImages) {
    const body = qs("#mail-body");
    const imagesBtn = qs("#mail-load-images");
    if (!current) return;

    if (!current.html) {
        imagesBtn.classList.add("hidden");
        body.innerHTML = `<pre class="mail-text">${escapeHtml(current.text || "(leer)")}</pre>`;
        return;
    }

    // HTML mail: sandboxed iframe, no scripts, no same-origin access.
    // Remote content (tracking pixels, fonts) is blocked unless the user allows images.
    const hasRemote = /\b(?:src|background)\s*=\s*["']?https?:/i.test(current.html);
    imagesBtn.classList.toggle("hidden", allowImages || !hasRemote);
    const imgSrc = allowImages ? "data: cid: https:" : "data: cid:";
    const csp = `default-src 'none'; img-src ${imgSrc}; style-src 'unsafe-inline'; font-src data:`;
    const frame = document.createElement("iframe");
    frame.className = "mail-frame";
    frame.setAttribute("sandbox", "allow-popups allow-popups-to-escape-sandbox");
    frame.setAttribute("referrerpolicy", "no-referrer");
    frame.srcdoc = `<!doctype html><html><head><meta charset="utf-8">
        <meta http-equiv="Content-Security-Policy" content="${csp}">
        <base target="_blank">
        <style>body{font-family:system-ui,sans-serif;margin:16px;color:#111;background:#fff;word-wrap:break-word}img{max-width:100%;height:auto}</style>
        </head><body>${_stripMetaRefresh(current.html)}</body></html>`;
    body.replaceChildren(frame);
}

// A <meta http-equiv="refresh"> could navigate the frame to a remote URL.
function _stripMetaRefresh(html) {
    return html.replace(/<meta\b[^>]*http-equiv[^>]*>/gi, "");
}

// -- Actions ------------------------------------------------------------

async function _summarize() {
    if (!current) return;
    const box = qs("#mail-summary");
    const btn = qs("#mail-summarize");
    box.classList.remove("hidden");
    box.innerHTML = '<span class="mail-summary-loading">Fasse zusammen … (das lokale LLM braucht etwas)</span>';
    btn.disabled = true;
    try {
        const { summary } = await summarizeMail(current.uid, current.account);
        box.innerHTML = `<strong>Zusammenfassung</strong><p>${escapeHtml(summary)}</p>`;
    } catch (err) {
        box.innerHTML = `<span class="mail-summary-error">Zusammenfassung fehlgeschlagen: ${escapeHtml(err.message)}</span>`;
    } finally {
        btn.disabled = false;
    }
}

async function _markRead() {
    if (!current || current.seen) return;
    const btn = qs("#mail-mark-read");
    btn.disabled = true;
    try {
        await markMailRead(current.uid, current.account);
        current.seen = true;
        btn.textContent = "✓ Gelesen";
        document.dispatchEvent(new CustomEvent("mail-changed"));
    } catch (err) {
        btn.disabled = false;
        showAlert("error", `Konnte nicht als gelesen markiert werden: ${err.message}`);
    }
}
