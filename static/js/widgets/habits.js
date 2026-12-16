// Habits: check off today (click or voice "Sport erledigt"), streaks, weekly grid.

import { addHabit, checkHabit, deleteHabit, fetchHabits } from "../api.js";
import { LOCALE } from "../lib/format.js";
import { escapeHtml } from "../lib/html.js";
import { showAlert } from "../ui.js";

const weekday = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString(LOCALE, { weekday: "narrow" });

function compactHtml(habits) {
    if (!habits.length) {
        return `<p class="dash-hint">Noch keine Gewohnheiten.</p>
                <button class="connect-btn" type="button" data-habit-setup>Gewohnheit anlegen</button>`;
    }
    return `<ul class="habit-list">${habits.map(h => `
        <li class="habit-row ${h.done_today ? "is-done" : ""}">
            <button class="habit-check" type="button" data-habit-toggle="${h.id}" data-done="${h.done_today ? 1 : 0}"
                    title="${h.done_today ? "Heute wieder offen" : "Heute erledigt"}">${h.done_today ? "✓" : ""}</button>
            <span class="habit-name">${escapeHtml(h.icon ? `${h.icon} ${h.name}` : h.name)}</span>
            ${h.streak > 1 ? `<span class="habit-streak">🔥 ${h.streak}</span>` : ""}
        </li>`).join("")}</ul>`;
}

function expandedHtml(habits) {
    const days = habits[0]?.week.map(w => w.day) ?? [];
    return `
        <form class="habit-add" data-habit-form autocomplete="off">
            <input type="text" name="icon" class="dash-input habit-icon-input" placeholder="🏃" maxlength="4">
            <input type="text" name="name" class="dash-input" placeholder="Neue Gewohnheit, z. B. Sport" maxlength="40" required>
            <button type="submit" class="icon-btn" title="Hinzufügen">+</button>
        </form>
        ${habits.length ? `
        <table class="habit-grid">
            <thead><tr><th></th>${days.map(d => `<th>${weekday(d)}</th>`).join("")}<th>Serie</th><th></th></tr></thead>
            <tbody>${habits.map(h => `
                <tr>
                    <td class="habit-name">${escapeHtml(h.icon ? `${h.icon} ${h.name}` : h.name)}</td>
                    ${h.week.map(w => `<td><button class="habit-cell ${w.done ? "is-done" : ""}" type="button"
                        data-habit-toggle="${h.id}" data-day="${w.day}" data-done="${w.done ? 1 : 0}"
                        title="${w.day}">${w.done ? "✓" : ""}</button></td>`).join("")}
                    <td class="habit-streak">${h.streak ? `🔥 ${h.streak}` : "–"}</td>
                    <td><button class="log-delete-btn" type="button" data-habit-delete="${h.id}" title="Löschen">&times;</button></td>
                </tr>`).join("")}
            </tbody>
        </table>` : '<p class="dash-hint">Leg oben deine erste Gewohnheit an. Abhaken geht auch per Sprache: „Sport erledigt".</p>'}`;
}

function bindActions(container, ctx) {
    container.addEventListener("click", async (e) => {
        const toggle = e.target.closest("[data-habit-toggle]");
        const del = e.target.closest("[data-habit-delete]");
        if (e.target.closest("[data-habit-setup]")) return ctx.expand();
        if (toggle) {
            ctx.update(await checkHabit(Number(toggle.dataset.habitToggle), toggle.dataset.done !== "1", toggle.dataset.day || null));
        } else if (del && confirm("Gewohnheit löschen? Der Verlauf wird ausgeblendet.")) {
            ctx.update(await deleteHabit(Number(del.dataset.habitDelete)));
        }
    });
    container.addEventListener("submit", async (e) => {
        const form = e.target.closest("[data-habit-form]");
        if (!form) return;
        e.preventDefault();
        try {
            const habits = await addHabit(form.name.value, form.icon.value);
            form.reset();
            ctx.update(habits);
        } catch (err) {
            showAlert("error", `Konnte nicht gespeichert werden: ${err.message}`);
        }
    });
}

export default {
    id: "habits",
    title: "Gewohnheiten",
    zone: "today",
    refreshMs: 60_000,
    refreshOn: ["command"],

    load: fetchHabits,

    render(ctx, habits) {
        const done = habits.filter(h => h.done_today).length;
        ctx.setMeta(habits.length ? `${done}/${habits.length} heute` : "");
        ctx.body.innerHTML = compactHtml(habits);
    },

    actions: bindActions,     // card body and Großansicht

    async renderExpanded(el, habits) {
        // Keep the add form (and what is typed in it); only redraw the grid.
        const typing = el.querySelector("[data-habit-form]")?.contains(document.activeElement);
        if (typing) {
            const grid = document.createElement("div");
            grid.innerHTML = expandedHtml(habits ?? await fetchHabits());
            el.querySelector(".habit-grid, .dash-hint")?.replaceWith(grid.querySelector(".habit-grid, .dash-hint"));
            return;
        }
        el.innerHTML = expandedHtml(habits ?? await fetchHabits());
    },
};
