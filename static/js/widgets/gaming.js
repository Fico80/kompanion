// "🎮 Gaming" quick tile top left (first of the own tiles): release local model memory while playing.
// Compact: icon + label + short state ("An", "…", "!"); details are in the tooltip.
import { fetchGaming, setGaming } from "../api.js";
import { showAlert } from "../ui.js";
import { refreshTopbarTiles } from "../tiles.js";

let pending = false;
const LABELS = { ready: "bereit", starting: "startet / noch nicht bereit", stopped: "gestoppt" };

export default {
    id: "gaming",
    title: "Gaming-Modus",
    mount: "#gaming-tile",
    // The state only changes when you toggle it (no voice command), and the click response
    // carries the new state: load once, then never poll.
    refreshMs: Infinity,
    load: fetchGaming,
    render(ctx, state) {
        const busy = pending || state.busy;
        const button = ctx.root;
        button.disabled = busy || !state.available;
        button.dataset.enabled = String(state.enabled);
        button.dataset.nextEnabled = String(state.next_enabled);
        button.setAttribute("aria-pressed", String(state.enabled));
        button.classList.toggle("is-active", state.enabled);
        button.classList.toggle("has-warning", Boolean(state.error));
        button.classList.toggle("is-busy", busy);
        button.hidden = !state.available;          // no local models configured: nothing to toggle
        const subtitle = busy ? "Modelle umschalten …" : state.error ? "Fehler – erneut versuchen" : state.enabled ? "Aktiv · Klick startet lokale KI wieder" : "Aus · Klick gibt GPU-Speicher frei";
        button.querySelector(".topbar-gaming-state").textContent = busy ? "…" : state.error ? "!" : state.enabled ? "An" : "";
        button.title = [
            `Gaming-Modus: ${subtitle}`,
            "Dashboard bleibt verfügbar. Lokale Sprach- und KI-Funktionen pausieren.",
            ...state.servers.map(s => `${s.label}: ${LABELS[s.state]}`),
            state.error,
        ].filter(Boolean).join("\n");
        button.setAttribute("aria-label", button.title.replaceAll("\n", ". "));
        refreshTopbarTiles();          // its width may have changed -> recount what fits next to it
    },
    bind(ctx) {
        ctx.root.addEventListener("click", async () => {
            if (pending || ctx.root.disabled) return;
            const enabled = ctx.root.dataset.nextEnabled === "true";
            pending = true;
            ctx.root.disabled = true;
            ctx.root.classList.add("is-busy");
            ctx.root.querySelector(".topbar-gaming-state").textContent = "…";
            try {
                const result = await setGaming(enabled);
                pending = false;
                ctx.update(result);
                showAlert(result.error ? "error" : "success", result.error || (result.enabled
                    ? "Gaming-Modus aktiv. Lokale KI-Server gestoppt."
                    : "Gaming-Modus aus. Zuvor laufende lokale KI-Server sind wieder bereit."));
            } catch (_) {
                showAlert("error", "Gaming-Modus konnte nicht umgeschaltet werden. Status wird neu geladen.");
            } finally {
                pending = false;
                ctx.reload();
            }
        });
    },
};
