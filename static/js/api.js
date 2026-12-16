// Thin backend API wrapper. UI modules should not repeat fetch details.

const JSON_HEADERS = { "Content-Type": "application/json" };

async function requestJson(url, options = {}) {
    const response = await fetch(url, options);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response.json();
}

export function executeBackendCommand(command) {
    return requestJson("/api/execute", {
        method: "POST",
        headers: JSON_HEADERS,
        body: JSON.stringify({ command }),
    });
}

export function fetchSuggestions() {
    return requestJson("/api/memory/suggestions");
}

export function fetchLogs(limit = 200) {
    return requestJson(`/api/logs?limit=${limit}`);
}

export function fetchSettings() {
    return requestJson("/api/settings");
}

export function saveSettings(payload) {
    return requestJson("/api/settings", {
        method: "POST",
        headers: JSON_HEADERS,
        body: JSON.stringify(payload),
    });
}

export function deleteLog(id) {
    return fetch(`/api/logs/${id}`, { method: "DELETE" });
}

export function deleteAllLogs() {
    return fetch("/api/logs", { method: "DELETE" });
}

// -- Dashboard ------------------------------------------------------

function postJson(url, payload) {
    return requestJson(url, {
        method: "POST",
        headers: JSON_HEADERS,
        body: JSON.stringify(payload ?? {}),
    });
}

export const fetchMedia      = ()       => requestJson("/api/media");
export const sendMedia       = (action) => postJson(`/api/media/${action}`);
export const fetchVolume     = ()       => requestJson("/api/volume");
export const setVolume       = (body)   => postJson("/api/volume", body);
export const setMic          = (body)   => postJson("/api/mic", body);
export const fetchAudioDevices = ()     => requestJson("/api/audio/devices");
export const setAudioDevice  = (kind, name) => postJson(`/api/audio/${kind}`, { name });
export const fetchBrightness = ()       => requestJson("/api/brightness");
export const setBrightness   = (value, monitor) => postJson("/api/brightness", { value, monitor });
export const fetchWeather    = ()       => requestJson("/api/weather");

export const fetchTasks   = ()     => requestJson("/api/tasks");
export const addTask      = (text, due = null) => postJson("/api/tasks", { text, due });
export const deleteTask   = (id)   => requestJson(`/api/tasks/${id}`, { method: "DELETE" });
const gTask = (listId, id) => `/api/google-tasks/${encodeURIComponent(listId)}/${encodeURIComponent(id)}`;
export const completeGoogleTask = (listId, id) => postJson(`${gTask(listId, id)}/done`);
export const reopenGoogleTask   = (listId, id) => postJson(`${gTask(listId, id)}/reopen`);
export const deleteGoogleTask   = (listId, id) => requestJson(gTask(listId, id), { method: "DELETE" });
export const completeTask = (id)   => postJson(`/api/tasks/${id}/done`);
export const reopenTask   = (id)   => postJson(`/api/tasks/${id}/reopen`);

export const fetchTimers = () => requestJson("/api/timers");
export const cancelTimer = (id) =>
    requestJson(`/api/timers/${encodeURIComponent(id)}`, { method: "DELETE" });

export const fetchTiles = () => requestJson("/api/tiles");
export const saveTiles  = (tiles) => requestJson("/api/tiles", {
    method: "PUT",
    headers: JSON_HEADERS,
    body: JSON.stringify(tiles),
});

// -- Notes ----------------------------------------------------------

export const fetchNotes = (query = "") =>
    requestJson(`/api/notes${query ? `?q=${encodeURIComponent(query)}` : ""}`);
export const fetchNote = (name) => requestJson(`/api/notes/${encodeURIComponent(name)}`);

export const fetchCalendar = (days = 7) => requestJson(`/api/calendar?days=${days}`);
export const fetchSystem   = ()         => requestJson("/api/system");
export const fetchNetwork  = ()         => requestJson("/api/system/network");
export const fetchMail     = ()         => requestJson("/api/mail");

export const fetchActivity = (after = 0) => requestJson(`/api/activity?after=${after}`);

// account: "main" (MAIL_*) or "parcels" (PARCEL_*, second mailbox used only for parcels)
const mailUrl = (uid, account, action = "") =>
    `/api/mail/${encodeURIComponent(uid)}${action}${account && account !== "main" ? `?account=${encodeURIComponent(account)}` : ""}`;
export const fetchMailMessage = (uid, account) => requestJson(mailUrl(uid, account));
export const markMailRead     = (uid, account) => postJson(mailUrl(uid, account, "/read"));
export const markAllMailRead  = () => postJson("/api/mail/read-all");
export const summarizeMail    = (uid, account) => postJson(mailUrl(uid, account, "/summary"));

// -- Productivity & info widgets --------------------------------------

export const fetchFocus     = ()          => requestJson("/api/focus");
export const startFocus     = (minutes)   => postJson("/api/focus/start", { minutes });
export const stopFocus      = ()          => postJson("/api/focus/stop");
export const fetchHabits    = ()          => requestJson("/api/habits");
export const addHabit       = (name, icon = "") => postJson("/api/habits", { name, icon });
export const deleteHabit    = (id)        => requestJson(`/api/habits/${id}`, { method: "DELETE" });
export const checkHabit     = (id, done, day = null) => postJson(`/api/habits/${id}/check`, { done, day });
export const fetchTransit   = ()          => requestJson("/api/transit");
export const fetchParcels   = ()          => requestJson("/api/parcels");

// Job applications recognised from the main inbox (archived ones included; the card filters).
export const fetchJobs  = ()            => requestJson("/api/jobs?archived=true");
export const scanJobs   = (rebuild = false) => postJson(`/api/jobs/scan${rebuild ? "?rebuild=true" : ""}`);
export const updateJob  = (id, changes) => requestJson(`/api/jobs/${id}`, {
    method: "PATCH", headers: JSON_HEADERS, body: JSON.stringify(changes),
});
export const deleteJob  = (id)          => requestJson(`/api/jobs/${id}`, { method: "DELETE" });
export const fetchProcesses = (limit = 8) => requestJson(`/api/system/processes?limit=${limit}`);

export const saveNote = (name, note) => requestJson(`/api/notes${name ? `/${encodeURIComponent(name)}` : ""}`, {
    method: name ? "PUT" : "POST", headers: JSON_HEADERS, body: JSON.stringify(note),
});
export const deleteNote = (name, revision) => requestJson(`/api/notes/${encodeURIComponent(name)}?revision=${encodeURIComponent(revision)}`, { method: "DELETE" });
export const organizeNote = (content) => requestJson("/api/notes/organize", {
    method: "POST", headers: JSON_HEADERS, body: JSON.stringify({ content }),
});

export const fetchGaming = () => requestJson("/api/gaming");
export const setGaming = (enabled) => requestJson("/api/gaming", {
    method: "POST", headers: JSON_HEADERS, body: JSON.stringify({ enabled }),
});
