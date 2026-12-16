// Fit the dashboard to the window height: if the three card rows don't fit, the card area
// is zoomed out (like Ctrl+Minus, but only the cards) so everything is visible without
// scrolling. Never zooms in; below MIN_ZOOM it stays readable and scrolls instead.

import { qs } from "../lib/dom.js";

const MIN_ZOOM = 0.7;
const BOTTOM_GAP = 16;     // px kept free below the last card row

let frame = 0;

function apply() {
    const view = qs("#tab-dashboard");
    const layout = qs("#tab-dashboard .dash-layout");
    if (!view || !layout || view.classList.contains("hidden")) return;

    layout.style.zoom = "";                          // measure at 100 %
    const natural = layout.getBoundingClientRect();
    if (!natural.height) return;
    const available = window.innerHeight - (natural.top + window.scrollY) - BOTTOM_GAP;
    const zoom = Math.max(MIN_ZOOM, Math.min(1, available / natural.height));
    if (zoom < 0.995) layout.style.zoom = zoom.toFixed(3);
}

/** Re-fit on the next frame (coalesces resize bursts). */
export function fitDashboard() {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(apply);
}

export function initFit() {
    window.addEventListener("resize", fitDashboard);
    fitDashboard();
}
