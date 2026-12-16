// Dashboard: builds cards from the registry and wires them to one scheduler.
// Adding a card = write a widget in js/widgets/ and list it in registry.js.
//
// Hooks a widget may define besides load/render:
//   actions(container, ctx)  event delegation; called for the card body AND for each Großansicht
//   bind(ctx)                one-time setup of the card itself (skeleton, header buttons …)

import { fitDashboard, initFit } from "./fit.js";
import { qs } from "../lib/dom.js";
import { createCard, createMountContext, markEmpty } from "./card.js";
import { initExpand, openExpanded, refreshExpanded } from "./expand.js";
import { WIDGETS } from "./registry.js";
import { Scheduler } from "./scheduler.js";

const scheduler = new Scheduler();

export function initDashboard() {
    initExpand();
    initFit();
    const contexts = new Map();
    const expand = (widget) => openExpanded(widget, () => scheduler.data(widget.id), contexts.get(widget.id));

    for (const widget of WIDGETS) {
        let ctx;
        if (widget.mount) {
            const el = qs(widget.mount);
            ctx = createMountContext(el);
            if (widget.renderExpanded) {
                el.addEventListener("click", () => expand(widget));
            }
        } else {
            ctx = createCard(widget, expand);
            qs(`.zone[data-zone="${widget.zone}"] .zone-grid`).appendChild(ctx.root);
        }
        contexts.set(widget.id, ctx);

        // The one way a widget gets drawn (scheduler loads and action results alike):
        // render, then fade the card if it only says "Keine …".
        const paint = (data) => {
            widget.render(ctx, data);
            if (!widget.mount) markEmpty(ctx);
        };

        // Actions inside a widget (check a task, start focus …) push fresh data back.
        ctx.update = (data) => {
            scheduler.set(widget.id, data);
            paint(data);
            refreshExpanded(widget.id, data);
        };
        ctx.reload = () => scheduler.refresh([widget.id]);
        ctx.expand = () => expand(widget);
        widget.bind?.(ctx);
        widget.actions?.(ctx.body, ctx);
        scheduler.add(widget, ctx, paint);
    }

    // Typed or spoken commands can change tasks, timers, habits, focus …
    document.addEventListener("command-executed", () => scheduler.refreshOn("command"));
    document.addEventListener("mail-changed", () => scheduler.refreshOn("mail"));
    // Back to the browser tab: resume, and refresh widgets that want to be current when seen.
    document.addEventListener("visibilitychange", () => {
        if (document.hidden || !scheduler.active) return;
        scheduler.start();
        scheduler.refreshOn("show");
    });
    // Alt+Tab back to the browser window (the tab itself stayed visible).
    window.addEventListener("focus", () => {
        if (scheduler.active && !document.hidden) scheduler.refreshOn("show");
    });
}

export const startDashboard = () => scheduler.start();

/** Cards only poll while the dashboard page is shown; the top bar always runs. */
export const setDashboardVisible = (visible) => {
    scheduler.setCardsVisible(visible);
    if (!visible) return;
    fitDashboard();                   // sizes are only measurable while the page is shown
    scheduler.refreshOn("show");      // back from Notizen/Verlauf/Einstellungen
};
