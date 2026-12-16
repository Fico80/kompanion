// Command execution and keyboard history for the command input.

import { executeBackendCommand } from "./api.js";
import { qs, on } from "./lib/dom.js";
import { readJson, writeJson } from "./lib/storage.js";
import { showAlert, setLoading } from "./ui.js";

const MAX_HISTORY = 8;
const HISTORY_KEY = "assistant_history";

let commandHistory = [];
let historyIndex   = -1;

export function initCommands() {
    commandHistory = readJson(HISTORY_KEY, []);
    _bindInput();
    _bindCommandBox();
}

// -- Collapsible command box (icon top right) -------------------------
// Opening it also shows the panel with "Meine Kacheln" + "Oft benutzt" (tiles.js).

export function openCommandBox() {
    qs("#command-box").classList.add("is-open");
    qs("#command-toggle").setAttribute("aria-expanded", "true");
    qs("#command-input").focus();
}

export function closeCommandBox() {
    qs("#command-box").classList.remove("is-open");
    qs("#command-toggle").setAttribute("aria-expanded", "false");
    qs("#command-input").blur();
}

function _isTyping(target) {
    return target instanceof HTMLElement &&
        (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName));
}

function _bindCommandBox() {
    const box = qs("#command-box");
    on(qs("#command-toggle"), "click", () =>
        box.classList.contains("is-open") ? closeCommandBox() : openCommandBox());

    on(document, "keydown", (e) => {
        const ctrlK = (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k";
        if (ctrlK || (e.key === "/" && !_isTyping(e.target))) {
            e.preventDefault();
            openCommandBox();
        } else if (e.key === "Escape" && box.classList.contains("is-open") && !document.querySelector("dialog[open]")) {
            closeCommandBox();
        }
    });

    // Click elsewhere closes it, unless something is typed or a dialog opened from the
    // panel ("Neue Kachel") is in use.
    on(document, "pointerdown", (e) => {
        if (box.classList.contains("is-open") && !box.contains(e.target) && !e.target.closest("dialog")
                && !qs("#command-input").value.trim()) {
            closeCommandBox();
        }
    });
}

// ── Public ────────────────────────────────────────────────────────

/** Runs a command and notifies widgets via the "command-executed" event. */
export async function executeCommand(text) {
    const command = text.trim();
    if (!command) return;

    setLoading(true);
    try {
        const data   = await executeBackendCommand(command);
        const result = data.result;
        const stage  = data.parsed?._stage ?? "?";
        const action = data.parsed?.action  ?? "?";

        if (result.success) {
            showAlert("success", result.message, stage, action);
            _addToHistory(command, "success", stage, action);
            qs("#command-input").value = "";
        } else {
            showAlert("error", result.message, stage, action);
            _addToHistory(command, "error", stage, action);
        }
        document.dispatchEvent(new CustomEvent("command-executed", { detail: { command, action, result } }));
    } catch (err) {
        showAlert("error", `Verbindungsfehler: ${err.message}. Läuft das Backend?`);
        _addToHistory(command, "error");
    } finally {
        setLoading(false);
        historyIndex = -1;
    }
}

// -- Input binding --------------------------------------------------

function _bindInput() {
    const input     = qs("#command-input");
    const submitBtn = qs("#submit-btn");

    on(submitBtn, "click", () => executeCommand(input.value));

    on(input, "keydown", (e) => {
        if (e.key === "Enter") {
            e.preventDefault();
            executeCommand(input.value);
        } else if (e.key === "ArrowUp") {
            e.preventDefault();
            _navigate("up");
        } else if (e.key === "ArrowDown") {
            e.preventDefault();
            _navigate("down");
        }
    });
}

// -- Keyboard history ----------------------------------------------

function _addToHistory(command, status, stage, action) {
    commandHistory = commandHistory.filter(i => i.command !== command);
    commandHistory.unshift({ command, status, stage, action, time: new Date().toLocaleTimeString() });
    if (commandHistory.length > MAX_HISTORY) commandHistory.pop();
    writeJson(HISTORY_KEY, commandHistory);
}

function _navigate(direction) {
    if (commandHistory.length === 0) return;
    const input = qs("#command-input");

    if (direction === "up" && historyIndex < commandHistory.length - 1) {
        historyIndex++;
    } else if (direction === "down") {
        if (historyIndex > 0) historyIndex--;
        else if (historyIndex === 0) { historyIndex = -1; input.value = ""; return; }
    }
    if (historyIndex >= 0) input.value = commandHistory[historyIndex].command;
}
