// Tab switching. Each tab name maps to its content element id.

import { qs, qsa, on } from "./lib/dom.js";
import { readJson, writeJson } from "./lib/storage.js";

const TAB_CONTENT = {
    dashboard: "tab-dashboard",
    notes:     "tab-notes",
    logs:      "tab-logs",
    settings:  "tab-settings",
};
const TAB_KEY = "assistant_tab";
const TAB_TITLES = {
    dashboard: "Dashboard",
    notes:     "Notizen",
    logs:      "Verlauf",
    settings:  "Einstellungen",
};

export function initTabs(onSwitch) {
    qsa(".tab-btn").forEach(btn => {
        on(btn, "click", () => _activate(btn.dataset.tab, onSwitch));
    });
    // A URL hash (/#notes) wins, otherwise reopen the last used tab.
    const fromHash = location.hash.slice(1);
    const saved = TAB_CONTENT[fromHash] ? fromHash : readJson(TAB_KEY, "dashboard");
    _activate(TAB_CONTENT[saved] ? saved : "dashboard", onSwitch);
}

function _activate(tab, onSwitch) {
    qsa(".tab-btn").forEach(b =>
        b.classList.toggle("active", b.dataset.tab === tab)
    );
    Object.entries(TAB_CONTENT).forEach(([name, id]) =>
        qs(`#${id}`).classList.toggle("hidden", name !== tab)
    );
    document.title = tab === "dashboard" ? "Kompanion" : `${TAB_TITLES[tab]} · Kompanion`;
    writeJson(TAB_KEY, tab);
    onSwitch?.(tab);
}
