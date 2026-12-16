// Polls the backend activity feed and shows voice commands as chat bubbles.

import { fetchActivity } from "./api.js";
import { showConversation } from "./ui.js";

const POLL_MS = 1500;
let lastId = null;

export async function initActivity() {
    try {
        // Start from "now": don't replay what was said before the page opened.
        lastId = (await fetchActivity(0)).last_id;
    } catch (_) {
        lastId = 0;
    }
    setInterval(_poll, POLL_MS);
}

async function _poll() {
    if (document.hidden || lastId === null) return;
    try {
        const { last_id, items } = await fetchActivity(lastId);
        if (last_id < lastId) {
            // Backend restarted: its counter starts again at 0.
            lastId = last_id;
            return;
        }
        lastId = last_id;
        for (const item of items) {
            if (item.source !== "voice") continue;   // typed commands show their own result
            showConversation(item);
            document.dispatchEvent(new CustomEvent("command-executed", {
                detail: { command: item.text, result: { success: item.success, message: item.reply } },
            }));
        }
    } catch (_) { /* backend offline */ }
}
