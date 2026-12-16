// Card shell for a widget: header (title, meta, actions, expand) + body.
// Widgets only ever touch the ctx object, never the card DOM directly.

import { escapeHtml } from "../lib/html.js";

export function createCard(widget, onExpand) {
    const card = document.createElement("article");
    card.className = `dash-card dash-card--${widget.id}`;
    card.dataset.widget = widget.id;
    if (widget.span > 1) card.style.gridColumn = `span ${widget.span}`;

    const title = escapeHtml(widget.title);
    card.innerHTML = `
        <header class="card-head">
            ${widget.renderExpanded
                ? `<button class="card-title" type="button" title="Großansicht">${title}</button>`
                : `<span class="card-title">${title}</span>`}
            <span class="card-meta"></span>
            <span class="card-actions"></span>
            ${widget.renderExpanded ? '<button class="card-expand" type="button" title="Großansicht">⤢</button>' : ""}
        </header>
        <div class="card-body"></div>`;

    if (widget.renderExpanded) {
        card.querySelectorAll(".card-title, .card-expand").forEach(btn =>
            btn.addEventListener("click", () => onExpand(widget)));
    }
    return makeContext(card, card.querySelector(".card-body"), card.querySelector(".card-meta"),
        card.querySelector(".card-actions"));
}

/** Widgets mounted outside a card (top bar clock/system) get the same ctx API. */
export function createMountContext(el) {
    return makeContext(el, el, null, null);
}

function makeContext(root, body, meta, actions) {
    return {
        root,
        body,
        setMeta(html) { if (meta) meta.innerHTML = html ?? ""; },
        setActions(html) { if (actions) actions.innerHTML = html ?? ""; },
        setError(message) {
            root.classList.toggle("has-error", Boolean(message));
            if (message) root.classList.remove("is-empty");     // an error must not fade out
            if (message) body.innerHTML = `<div class="empty-history">${escapeHtml(message)}</div>`;
        },
    };
}

// -- Empty cards step back ------------------------------------------------------
// A card whose body shows only an empty-state message ("Keine Termine.") gets
// .is-empty: faded, message centred. Input fields (e.g. "Neue Aufgabe …") and hints
// don't count as content.

const EMPTY_MARKERS = ".empty-history";
const NOT_CONTENT = "form, button, input, select, textarea, label, .dash-hint";

export function isEmptyBody(body) {
    if (!body.querySelector(EMPTY_MARKERS)) return false;
    const walker = document.createTreeWalker(body, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        if (!node.textContent.trim()) continue;
        const parent = node.parentElement;
        if (parent.closest(EMPTY_MARKERS) || parent.closest(NOT_CONTENT)) continue;
        return false;     // real content
    }
    return true;
}

export function markEmpty(ctx) {
    ctx.root.classList.toggle("is-empty", !ctx.root.classList.contains("has-error") && isEmptyBody(ctx.body));
}
