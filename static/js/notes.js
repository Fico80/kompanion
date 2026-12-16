import { fetchNote, fetchNotes, saveNote, deleteNote, organizeNote } from "./api.js";
import { qs, on, setHtml } from "./lib/dom.js";
import { escapeHtml } from "./lib/html.js";
import { renderMarkdown } from "./lib/markdown.js";
import { emptyState, noteListItem } from "./templates.js";
import { showAlert } from "./ui.js";

let active = null;
let dirty = false;
let busy = false;
let searchHandle;
let listVersion = 0;
let openVersion = 0;
const esc = escapeHtml;

function mayLeave() {
    return !busy && (!dirty || window.confirm("Ungespeicherte Änderungen verwerfen?"));
}

export function initNotes() {
    on(qs("#notes-search"), "input", () => {
        clearTimeout(searchHandle);
        searchHandle = setTimeout(() => loadNotes(), 200);
    });
    on(qs("#notes-filter"), "change", () => loadNotes());
    on(qs("#note-new"), "click", () => {
        if (!mayLeave()) return;
        ++openVersion;
        active = null;
        editor({ content: "", category: "", important: false, archived: false });
        loadNotes();
        qs("#note-content").focus();
    });
    on(qs("#notes-list"), "click", e => {
        const item = e.target.closest("[data-note]");
        if (item && mayLeave()) openNote(item.dataset.note);
    });
    window.addEventListener("beforeunload", e => {
        if (dirty) { e.preventDefault(); e.returnValue = ""; }
    });
    document.addEventListener("command-executed", () => loadNotes());
}

export async function loadNotes() {
    const version = ++listVersion;
    const query = qs("#notes-search").value.trim();
    try {
        const notes = await fetchNotes(query);
        if (version !== listVersion) return;
        const filter = qs("#notes-filter").value;
        const visible = notes.filter(n => filter === "archived" ? n.archived : !n.archived && (filter !== "important" || n.important));
        const groups = new Map();
        visible.sort((a, b) => Number(b.important) - Number(a.important) || b.modified.localeCompare(a.modified));
        for (const note of visible) {
            const group = filter === "important" || note.important ? "★ Wichtig" : note.category;
            if (!groups.has(group)) groups.set(group, []);
            groups.get(group).push(note);
        }
        setHtml(qs("#notes-list"), visible.length ? [...groups].map(([title, items]) =>
            `<section class="note-group"><h3>${esc(title)} <small>${items.length}</small></h3>${items.map(n => noteListItem({ ...n, title: `${n.important ? "★ " : ""}${n.title}`, preview: `${n.category} · ${n.preview}` }, n.name === active?.name)).join("")}</section>`
        ).join("") : emptyState(query ? "Keine passende Notiz." : "Keine Notizen in dieser Ansicht. Erstelle eine neue Notiz."));
    } catch (_) {
        if (version === listVersion) showAlert("error", "Notizen konnten nicht geladen werden.");
    }
}

async function openNote(name) {
    const version = ++openVersion;
    try {
        const note = await fetchNote(name);
        if (version !== openVersion) return;
        active = note;
        editor(note);
        loadNotes();
    } catch (_) { showAlert("error", "Notiz konnte nicht geöffnet werden."); }
}

function payload() {
    return {
        content: qs("#note-content").value,
        category: qs("#note-category").value,
        important: qs("#note-important").checked,
        archived: qs("#note-archived").checked,
        revision: active?.revision || null,
    };
}

function editor(note) {
    dirty = false;
    setHtml(qs("#note-view"), `
        <form id="note-form">
            <div class="note-toolbar"><strong>${note.name ? "Notiz bearbeiten" : "Neue Notiz"}</strong>
                <span id="note-status" role="status">${note.name ? "Gespeichert" : "Noch nicht gespeichert"}</span>
            </div>
            <label for="note-category">Themenbereich</label>
            <input id="note-category" class="dash-input" maxlength="60" placeholder="Automatisch oder eigenes Thema" value="${esc(note.category)}">
            <div class="note-options">
                <label><input type="checkbox" id="note-important" ${note.important ? "checked" : ""}> ★ Wichtig</label>
                <label><input type="checkbox" id="note-archived" ${note.archived ? "checked" : ""}> Im Archiv</label>
            </div>
            <label for="note-content">Inhalt · Markdown möglich, z. B. # Titel</label>
            <textarea id="note-content" class="dash-input" maxlength="200000" required placeholder="# Titel deiner Notiz\n\nWas möchtest du festhalten?">${esc(note.content)}</textarea>
            <div class="note-toolbar">
                <button type="submit" class="dash-input">Speichern</button>
                <button type="button" class="dash-input" id="note-organize">Vom Assistenten einordnen</button>
                <button type="button" class="dash-input" id="note-preview-toggle">Vorschau</button>
                ${note.name ? '<button type="button" class="dash-input" id="note-delete">Löschen</button>' : ""}
            </div>
            <div id="note-preview" class="hidden"></div>
        </form>`);
    const form = qs("#note-form");
    const changed = () => {
        dirty = true;
        qs("#note-status").textContent = "Ungespeicherte Änderungen";
        if (!qs("#note-preview").classList.contains("hidden")) preview();
    };
    on(form, "input", changed);
    on(form, "submit", e => {
        e.preventDefault();
        run(async () => {
            const saved = await saveNote(active?.name, payload());
            active = saved;
            editor(saved);
            await loadNotes();
            showAlert("success", "Notiz gespeichert.");
        });
    });
    on(qs("#note-organize"), "click", () => {
        if (!qs("#note-content").value.trim()) return;
        run(async () => {
            const result = await organizeNote(qs("#note-content").value);
            qs("#note-category").value = result.category;
            // Never remove an importance flag the user has already set.
            qs("#note-important").checked ||= result.important;
            changed();
            showAlert("success", result.source === "assistant" ? "Einordnung vorgeschlagen. Du kannst sie ändern und speichern." : "Assistent nicht verfügbar. Einordnung anhand von Stichwörtern vorgeschlagen.");
        });
    });
    on(qs("#note-preview-toggle"), "click", () => {
        qs("#note-preview").classList.toggle("hidden");
        preview();
    });
    if (note.name) on(qs("#note-delete"), "click", () => {
        if (!window.confirm("Diese Notiz endgültig löschen?")) return;
        run(async () => {
            await deleteNote(active.name, active.revision);
            active = null;
            dirty = false;
            setHtml(qs("#note-view"), emptyState("Notiz gelöscht. Wähle eine Notiz oder erstelle eine neue."));
            await loadNotes();
        });
    });
}

function preview() {
    setHtml(qs("#note-preview"), renderMarkdown(qs("#note-content").value));
}

async function run(action) {
    if (busy) return;
    busy = true;
    qs("#note-form").setAttribute("aria-busy", "true");
    qs("#note-form").querySelectorAll("input,textarea,button").forEach(el => { el.disabled = true; });
    // Readonly controls remain available to payload() while a request is running.
    try { await action(); }
    catch (error) {
        showAlert("error", error.message.includes("409") ? "Die Notiz wurde inzwischen geändert. Kopiere deine Änderungen und öffne sie neu." : "Aktion fehlgeschlagen. Deine Eingaben bleiben erhalten.");
    } finally {
        busy = false;
        qs("#note-form")?.removeAttribute("aria-busy");
        qs("#note-form")?.querySelectorAll("input,textarea,button").forEach(el => { el.disabled = false; });
    }
}
