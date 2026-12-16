// "My Tiles": user-defined command tiles stored on the backend (data/tiles.json),
// plus the automatic "Frequently Used" suggestions that can be pinned as tiles.
// The tiles appear twice: as quick buttons in the top bar (left, next to the brand)
// and in the command panel, where they are edited / sorted / pinned.

import { fetchSuggestions, fetchTiles, saveTiles } from "./api.js";
import { openCommandBox } from "./commands.js";
import { escapeHtml } from "./lib/html.js";
import { qs, on, setHtml } from "./lib/dom.js";
import { emptyState, myTile, suggestionTile } from "./templates.js";
import { showAlert } from "./ui.js";

let tiles = [];
let editing = false;
let editIndex = null;      // index of the tile open in the dialog, null = new tile
let runCommand = () => {};

export function initTiles(executeCommand) {
    runCommand = executeCommand;
    on(qs("#tiles-add-btn"), "click", () => _openDialog(null));
    on(qs("#tiles-edit-btn"), "click", _toggleEditing);
    on(qs("#my-tiles"), "click", _onTileClick);
    on(qs("#suggestion-tiles"), "click", _onSuggestionClick);
    on(qs("#topbar-tiles"), "click", _onTopbarClick);
    on(qs("#topbar-tiles-more"), "click", openCommandBox);
    on(window, "resize", _markTopbarOverflow);
    _bindDialog();
    loadTiles();
    loadSuggestions();
    on(document, "command-executed", loadSuggestions);
}

export async function loadTiles() {
    try {
        tiles = await fetchTiles();
        _render();
    } catch (_) { /* backend offline */ }
}

export async function loadSuggestions() {
    try {
        const suggestions = await fetchSuggestions();
        const container = qs("#suggestion-tiles");
        setHtml(container, suggestions?.length
            ? suggestions.map(suggestionTile).join("")
            : emptyState("Erscheinen automatisch, wenn du Befehle öfter benutzt."));
    } catch (_) { /* backend not ready yet */ }
}

// -- Rendering --------------------------------------------------------

function _render() {
    _renderTopbar();
    const container = qs("#my-tiles");
    container.classList.toggle("is-editing", editing);
    qs("#tiles-edit-btn").classList.toggle("active", editing);
    qs("#tiles-edit-btn").textContent = editing ? "Fertig" : "Bearbeiten";
    qs("#tiles-edit-btn").classList.toggle("hidden", !tiles.length);

    if (!tiles.length) {
        editing = false;
        setHtml(container, emptyState('Weitere Kacheln über „+ Neu“ hinzufügen oder häufige Befehle mit 📌 anheften.'));
        return;
    }
    setHtml(container, tiles.map((tile, i) => myTile(tile, i, editing, tiles.length)).join(""));
}

// -- Top bar quick buttons --------------------------------------------

function _renderTopbar() {
    const list = qs("#topbar-tiles");
    // No own tiles -> nothing here (new tiles are created in the command panel).
    setHtml(list, tiles.map((tile, i) => `<button class="topbar-tile" type="button" data-tile-index="${i}"
              title="${escapeHtml(tile.subtitle || tile.command)}">${escapeHtml(tile.title)}</button>`).join(""));
    requestAnimationFrame(_markTopbarOverflow);
}

const TILE_GAP = 6;
const MORE_WIDTH = 52;     // room kept for the "+N" button when not everything fits

/** Show as many buttons as fit between brand and clock; the rest is hidden and counted as "+N".
 *  Also called by the Gaming tile when its width changes ("An", hidden). */
export function refreshTopbarTiles() {
    requestAnimationFrame(_markTopbarOverflow);
}

function _markTopbarOverflow() {
    const buttons = [...qs("#topbar-tiles").children];
    const more = qs("#topbar-tiles-more");
    buttons.forEach(b => { b.hidden = false; });
    more.classList.add("hidden");
    // .topbar-left is capped before the clock; with all buttons shown it is at its maximum width.
    const left = qs(".topbar-left");
    const gaming = qs("#gaming-tile");
    const gamingWidth = gaming && !gaming.hidden ? gaming.offsetWidth + TILE_GAP : 0;
    const available = left.clientWidth - qs(".brand").offsetWidth - parseFloat(getComputedStyle(left).columnGap || 0) - gamingWidth;
    const needed = buttons.reduce((sum, b) => sum + b.offsetWidth + TILE_GAP, 0);
    const budget = needed > available ? available - MORE_WIDTH : available;
    let used = 0;
    let hidden = 0;
    for (const b of buttons) {
        used += b.offsetWidth + TILE_GAP;
        if (used > budget) { b.hidden = true; hidden++; }
    }
    more.classList.toggle("hidden", !hidden);
    more.textContent = `+${hidden}`;
    more.title = `${hidden} weitere Kachel${hidden === 1 ? "" : "n"}`;
}

function _onTopbarClick(e) {
    const button = e.target.closest("[data-tile-index]");
    if (button) runCommand(tiles[Number(button.dataset.tileIndex)].command);
}

function _toggleEditing() {
    editing = !editing;
    _render();
}

// -- Clicks -----------------------------------------------------------

function _onTileClick(e) {
    const tileEl = e.target.closest("[data-tile-index]");
    if (!tileEl) return;
    const index = Number(tileEl.dataset.tileIndex);
    const action = e.target.closest("[data-tile-action]")?.dataset.tileAction;

    if (action === "edit") return _openDialog(index);
    if (action === "delete") return _deleteTile(index);
    if (action === "left") return _moveTile(index, -1);
    if (action === "right") return _moveTile(index, 1);
    if (!editing) runCommand(tiles[index].command);
}

function _onSuggestionClick(e) {
    const tileEl = e.target.closest("[data-command]");
    if (!tileEl) return;
    const command = tileEl.dataset.command;

    if (e.target.closest("[data-pin]")) {
        if (tiles.some(t => t.command === command)) {
            showAlert("success", "Ist schon in deinen Kacheln.");
            return;
        }
        _persist([...tiles, { title: tileEl.dataset.title || command, subtitle: "", command }]);
        return;
    }
    runCommand(command);
}

// -- Mutations --------------------------------------------------------

function _deleteTile(index) {
    if (!confirm(`Kachel „${tiles[index].title}“ löschen?`)) return;
    _persist(tiles.filter((_, i) => i !== index));
}

function _moveTile(index, delta) {
    const target = index + delta;
    if (target < 0 || target >= tiles.length) return;
    const next = [...tiles];
    [next[index], next[target]] = [next[target], next[index]];
    _persist(next);
}

async function _persist(next) {
    try {
        tiles = await saveTiles(next);
        _render();
    } catch (err) {
        showAlert("error", `Kacheln konnten nicht gespeichert werden: ${err.message}`);
    }
}

// -- Dialog -----------------------------------------------------------

function _openDialog(index) {
    editIndex = index;
    const form = qs("#tile-form");
    const tile = index == null ? { title: "", subtitle: "", command: "" } : tiles[index];
    form.command.value = tile.command;
    form.title.value = tile.title;
    form.subtitle.value = tile.subtitle;
    qs("#tile-dialog-title").textContent = index == null ? "Neue Kachel" : "Kachel bearbeiten";
    qs("#tile-dialog").showModal();
    form.command.focus();
}

function _bindDialog() {
    const dialog = qs("#tile-dialog");
    const form = qs("#tile-form");
    on(qs("#tile-cancel-btn"), "click", () => dialog.close());
    // Click on the backdrop closes the dialog.
    on(dialog, "click", (e) => { if (e.target === dialog) dialog.close(); });

    on(form, "submit", (e) => {
        e.preventDefault();
        const tile = {
            command: form.command.value.trim(),
            title: form.title.value.trim() || form.command.value.trim(),
            subtitle: form.subtitle.value.trim(),
        };
        if (!tile.command) return;
        const next = [...tiles];
        if (editIndex == null) next.push(tile);
        else next[editIndex] = tile;
        dialog.close();
        _persist(next);
    });
}
