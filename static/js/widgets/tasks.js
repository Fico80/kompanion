// Tasks from Kompanion and Google Tasks in one list. New tasks go to Google Tasks
// ("Meine Aufgaben"); local only as fallback. Check off with undo (both sources);
// the expanded view adds due dates and delete.

import {
    addTask, completeGoogleTask, completeTask, deleteGoogleTask, deleteTask, fetchTasks, reopenGoogleTask, reopenTask,
} from "../api.js";
import { escapeHtml } from "../lib/html.js";
import { emptyState, taskItem } from "../templates.js";
import { showAlert } from "../ui.js";

const UNDO_MS = 5000;
const pending = new Map();   // task key -> undo timeout

const keyOf = (item) => `${item.dataset.source}:${item.dataset.taskId}`;

function googleHint(google) {
    if (google.enable_url) {
        return `<p class="dash-hint task-hint">Google-Aufgaben: die „Google Tasks API" ist noch aus –
            <a href="${escapeHtml(google.enable_url)}" target="_blank" rel="noopener noreferrer">aktivieren</a></p>`;
    }
    if (google.access === "none") {
        return `<p class="dash-hint task-hint">Google-Aufgaben fehlen –
            <a href="${google.reconnect_url}" target="_blank" rel="noopener">Kalender verbinden</a></p>`;
    }
    if (google.access === "read") {
        return `<p class="dash-hint task-hint">Zum Abhaken von Google-Aufgaben
            <a href="${google.reconnect_url}" target="_blank" rel="noopener">Kalender neu verbinden</a></p>`;
    }
    return "";
}

function listHtml({ tasks, google }, expanded) {
    const readOnly = google.access !== "write";
    const items = tasks.map(t => taskItem(t, { deletable: expanded, readOnly: readOnly && t.source === "google" }));
    const list = tasks.length ? `<ul class="task-list">${items.join("")}</ul>` : emptyState("Keine offenen Aufgaben.");
    return list + googleHint(google);
}

function formHtml(withDate) {
    return `
        <form class="task-add" data-task-form autocomplete="off">
            <input type="text" name="text" class="dash-input" placeholder="Neue Aufgabe …" maxlength="300">
            ${withDate ? '<input type="date" name="due" class="dash-input task-date" title="Fällig am (optional)">' : ""}
            <button type="submit" class="icon-btn" title="Aufgabe hinzufügen">+</button>
        </form>`;
}

/** The form is created once (so typing is never interrupted); only the list re-renders. */
function paint(container, data, expanded) {
    if (!container.querySelector("[data-task-form]")) {
        container.innerHTML = formHtml(expanded) + '<div class="task-list-wrap"></div>';
    }
    container.querySelector(".task-list-wrap").innerHTML = listHtml(data, expanded);
}

const setDone = (item, done) => item.dataset.source === "google"
    ? (done ? completeGoogleTask : reopenGoogleTask)(item.dataset.list, item.dataset.taskId)
    : (done ? completeTask : reopenTask)(Number(item.dataset.taskId));

/** One handler for card and expanded view (event delegation on the container). */
function bindActions(container, ctx) {
    container.addEventListener("submit", async (e) => {
        const form = e.target.closest("[data-task-form]");
        if (!form) return;
        e.preventDefault();
        const text = form.text.value.trim();
        if (!text) return;
        try {
            const data = await addTask(text, form.due?.value || null);
            form.reset();
            if (data.notice) showAlert("error", data.notice);
            ctx.update(data);
        } catch (err) {
            showAlert("error", `Aufgabe konnte nicht gespeichert werden: ${err.message}`);
        }
    });

    container.addEventListener("click", async (e) => {
        const item = e.target.closest("[data-task-id]");
        if (!item) return;
        const key = keyOf(item);
        try {
            if (e.target.closest("[data-delete-task]")) {
                ctx.update(await (item.dataset.source === "google"
                    ? deleteGoogleTask(item.dataset.list, item.dataset.taskId)
                    : deleteTask(Number(item.dataset.taskId))));
            } else if (e.target.closest("[data-undo]")) {
                clearTimeout(pending.get(key));
                pending.delete(key);
                ctx.update(await setDone(item, false));
            } else if (e.target.closest("[data-done]") && !item.classList.contains("is-done")) {
                // Done right away, but the row stays a moment with an undo button.
                await setDone(item, true);
                item.classList.add("is-done");
                item.querySelector("[data-done]").insertAdjacentHTML(
                    "afterend", '<button class="task-undo" data-undo type="button">Rückgängig</button>');
                pending.set(key, setTimeout(() => { pending.delete(key); ctx.reload(); }, UNDO_MS));
            }
        } catch (err) {
            showAlert("error", `Aufgabe: ${err.message}`);
        }
    });
}

export default {
    id: "tasks",
    title: "Aufgaben",
    zone: "today",
    refreshMs: 30_000,
    refreshOn: ["command"],

    load: fetchTasks,

    render(ctx, data) {
        if (pending.size) return;   // don't wipe a row that is waiting for "Rückgängig"
        ctx.setMeta(data.tasks.length ? `${data.tasks.length} offen` : "");
        paint(ctx.body, data, false);
    },

    actions: bindActions,     // card body and Großansicht

    async renderExpanded(el, data) {
        paint(el, data ?? await fetchTasks(), true);
    },
};
