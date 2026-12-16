// Entry point — wires all modules together.

import { initTabs }                          from "./tabs.js";
import { initCommands, executeCommand, closeCommandBox } from "./commands.js";
import { initDashboard, setDashboardVisible, startDashboard } from "./dashboard/index.js";
import { initTiles }                         from "./tiles.js";
import { initNotes, loadNotes }              from "./notes.js";
import { initLogs, loadLogs }                from "./logs.js";
import { initRuntimeStatus }                 from "./runtimeStatus.js";
import { initSettings, loadSettings }        from "./settings.js";
import { initActivity }                      from "./activity.js";
import { initMailViewer }                    from "./mailViewer.js";

document.addEventListener("DOMContentLoaded", () => {
    initCommands();
    initDashboard();
    // A tile in the command panel runs its command and closes the panel (result shows as a toast).
    initTiles(command => { closeCommandBox(); executeCommand(command); });
    initNotes();
    initLogs(executeCommand);
    initSettings();
    initRuntimeStatus();
    initActivity();
    initMailViewer();
    initTabs((tab) => {
        setDashboardVisible(tab === "dashboard");
        if (tab === "notes")    loadNotes();
        if (tab === "logs")     loadLogs();
        if (tab === "settings") loadSettings();
    });
    startDashboard();   // top bar (clock, system) runs on every page; cards only on the dashboard
});
