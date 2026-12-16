// Shared UI helpers: toast bubbles (results + voice conversation) and loading state.

import { qs } from "./lib/dom.js";
import { escapeHtml } from "./lib/html.js";
import { stageBadge } from "./templates.js";

export { escapeHtml };

const MAX_TOASTS = 4;
const RESULT_MS = 7000;
const CONVERSATION_MS = 12000;

/** Result of a typed command or a UI action. */
export function showAlert(type, text, stage, action) {
    const icon = type === "success" ? "✓" : "✕";
    _toast(`
        <div class="bubble bubble--reply ${type}">
            <span class="bubble-icon">${icon}</span>
            <span class="bubble-text">${escapeHtml(text)}${stageBadge(stage, action)}</span>
        </div>`, RESULT_MS);
}

/** A voice command: what was said (right) and what Kompanion answered (left). */
export function showConversation({ text, reply, success, mail_uid }) {
    _toast(`
        <div class="bubble bubble--user">
            <span class="bubble-who">🎙 Du</span>
            <span class="bubble-text">${escapeHtml(text)}</span>
        </div>
        ${reply ? `
        <div class="bubble bubble--reply ${success ? "success" : "error"}">
            <span class="bubble-who">Kompanion</span>
            <span class="bubble-text">${escapeHtml(reply)}</span>
            ${mail_uid ? `<button class="bubble-action" type="button" data-open-mail="${escapeHtml(mail_uid)}">Mail öffnen</button>` : ""}
        </div>` : ""}`, mail_uid ? CONVERSATION_MS * 2 : CONVERSATION_MS);
}

function _toast(html, lifetime) {
    const stack = qs("#toasts");
    const toast = document.createElement("div");
    toast.className = "toast";
    toast.innerHTML = html;
    toast.title = "Klicken zum Schließen";
    toast.addEventListener("click", () => _dismiss(toast));
    stack.appendChild(toast);
    while (stack.children.length > MAX_TOASTS) stack.firstElementChild.remove();
    setTimeout(() => _dismiss(toast), lifetime);
}

function _dismiss(toast) {
    if (!toast.isConnected || toast.classList.contains("is-leaving")) return;
    toast.classList.add("is-leaving");
    setTimeout(() => toast.remove(), 250);
}

export function setLoading(isLoading) {
    const commandInput = qs("#command-input");
    const submitBtn    = qs("#submit-btn");

    commandInput.disabled  = isLoading;
    submitBtn.disabled     = isLoading;
    submitBtn.style.opacity  = isLoading ? "0.5" : "1";
    commandInput.style.opacity = isLoading ? "0.7" : "1";
    // Only refocus when the command box is open (tiles also run commands).
    if (!isLoading && qs("#command-box")?.classList.contains("is-open")) commandInput.focus();
}
