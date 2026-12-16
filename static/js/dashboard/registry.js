// All dashboard widgets. Order inside a zone = order on screen.
//
// Widget contract (see js/widgets/*.js):
//   id, title            unique id, card title
//   zone + span          "now" | "today" | "inbox", columns (default 1) — or
//   mount                CSS selector to render outside a card (top bar)
//   refreshMs            reload interval while the dashboard is visible: number, function(lastData) -> number
//                        (e.g. faster while music plays), or Infinity = load once, then only on reload/events
//   refreshOn            ["command" | "mail" | "show"] reload after these events
//                        ("show" = the dashboard becomes visible again: tab/window switch, page switch)
//   load()               -> data (fetch)
//   render(ctx, data)    paint ctx.body (ctx.setMeta / setActions / update / reload / expand)
//   tick(ctx, data)      optional, every second (countdowns)
//   actions(el, ctx)     optional event delegation, called for the card body AND each Großansicht
//   bind(ctx)            optional, once: card-only setup (skeleton, header buttons)
//   renderExpanded(el, data)  optional "Großansicht"; expandedRefreshMs to refresh it

import agenda from "../widgets/agenda.js";
import clock from "../widgets/clock.js";
import focus from "../widgets/focus.js";
import gaming from "../widgets/gaming.js";
import habits from "../widgets/habits.js";
import jobs from "../widgets/jobs.js";
import mail from "../widgets/mail.js";
import media from "../widgets/media.js";
import system from "../widgets/system.js";
import tasks from "../widgets/tasks.js";
import transit from "../widgets/transit.js";
import weather from "../widgets/weather.js";

export const WIDGETS = [
    // top bar
    clock, system,
    // Meine Kacheln
    gaming,
    // Jetzt
    jobs, focus, weather,          // "Als Nächstes" is the top line of the Kalender card
    // Heute
    agenda, tasks, habits, transit,
    // Eingang (parcels are a section inside the mail card, see widgets/parcels.js)
    mail, media,
];
