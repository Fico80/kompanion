// "Großansicht": a large overlay that shows one widget's expanded view.
// While open, widgets with expandedRefreshMs re-render it periodically.

import { qs, on } from "../lib/dom.js";

let current = null;   // { widget, timer }

export function initExpand() {
    const dialog = qs("#expand-dialog");
    on(qs("#expand-close"), "click", () => dialog.close());
    on(dialog, "click", (e) => { if (e.target === dialog) dialog.close(); });
    on(dialog, "close", () => {
        clearInterval(current?.timer);
        current = null;
        qs("#expand-body").innerHTML = "";
    });
}

/**
 * Open the Großansicht of a widget. Each opening gets a fresh content element, so the
 * widget's actions(el, ctx) handlers (same as on the card) die with it when it closes.
 */
export async function openExpanded(widget, getData, ctx) {
    const dialog = qs("#expand-dialog");
    const body = qs("#expand-body");
    clearInterval(current?.timer);
    qs("#expand-title").textContent = widget.title;
    body.dataset.widget = widget.id;
    const el = document.createElement("div");
    el.className = "expand-content";
    el.innerHTML = '<div class="empty-history">Lädt …</div>';
    body.replaceChildren(el);
    widget.actions?.(el, ctx);
    if (!dialog.open) dialog.showModal();

    const render = async () => {
        try {
            await widget.renderExpanded(el, getData(), ctx);
        } catch (err) {
            el.innerHTML = `<div class="empty-history">Konnte nicht geladen werden: ${err.message}</div>`;
        }
    };
    current = { widget, el, timer: null };
    await render();
    if (widget.expandedRefreshMs) current.timer = setInterval(render, widget.expandedRefreshMs);
}

/** Re-render the open expanded view if it belongs to this widget (after an action). */
export function refreshExpanded(widgetId, data) {
    if (current?.widget.id !== widgetId) return;
    current.widget.renderExpanded(current.el, data);
}
