// Media: now playing (any MPRIS player via playerctl) + volume, microphone and brightness bars.
// The bars are native range inputs (keyboard + accessibility) drawn as filled pills; the
// device chips next to them are native selects (switch output/input, streams move along).

import {
    fetchAudioDevices, fetchBrightness, fetchMedia, fetchVolume, sendMedia,
    setAudioDevice, setBrightness, setMic, setVolume,
} from "../api.js";
import { escapeHtml } from "../lib/html.js";
import { showAlert } from "../ui.js";

async function load() {
    const [{ media }, volume, devices] = await Promise.all([
        fetchMedia(), fetchVolume(), fetchAudioDevices().catch(() => null),
    ]);
    return { media, volume, devices, fetchedAt: Date.now() };
}

const svg = (path) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
    stroke-linecap="round" stroke-linejoin="round">${path}</svg>`;
const ICON = {
    speaker: svg('<path d="M11 5 6 9H2v6h4l5 4z"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/><path d="M19 5a10 10 0 0 1 0 14"/>'),
    muted: svg('<path d="M11 5 6 9H2v6h4l5 4z"/><path d="m22 9-6 6M16 9l6 6"/>'),
    mic: svg('<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10a7 7 0 0 0 14 0M12 17v5"/>'),
    micOff: svg('<path d="m2 2 20 20"/><path d="M9 9v1a3 3 0 0 0 5.1 2.1M15 9.3V5a3 3 0 0 0-5.7-1.3"/><path d="M19 10a7 7 0 0 1-1.2 3.9M5 10a7 7 0 0 0 11 5.7M12 17v5"/>'),
    headset: svg('<path d="M3 14v-2a9 9 0 0 1 18 0v2"/><path d="M21 15a2 2 0 0 1-2 2h-1v-6h1a2 2 0 0 1 2 2zM3 15a2 2 0 0 0 2 2h1v-6H5a2 2 0 0 0-2 2z"/>'),
    display: svg('<rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8M12 17v4"/>'),
    camera: svg('<path d="m22 8-6 4 6 4z"/><rect x="2" y="6" width="14" height="12" rx="2"/>'),
    sun: svg('<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>'),
};

/** A filled pill bar wrapping a range input; --val drives the fill width. */
const bar = (attrs, icon, label) => `
    <label class="ctrl-bar is-disabled" style="--val:0">
        <span class="ctrl-bar-fill"></span>
        <span class="ctrl-bar-label">${icon}<span>${label}</span></span>
        <span class="ctrl-bar-value">…</span>
        <input type="range" min="0" max="100" ${attrs} disabled aria-label="${label}">
    </label>`;

/** Device chip: icon + short name drawn over an invisible native select. */
const deviceChip = (kind, title) => `
    <label class="ctrl-device is-disabled" title="${title}">
        <span class="ctrl-device-icon"></span>
        <span class="ctrl-device-name">–</span>
        <select data-device="${kind}" aria-label="${title}" disabled></select>
    </label>`;

const SKELETON = `
    <div class="media-now">
        <div class="media-art"></div>
        <div class="media-info">
            <span class="media-title">Nichts läuft</span>
            <span class="media-artist"></span>
            <div class="media-progress"><div class="media-progress-bar"></div></div>
            <div class="media-bottom">
                <div class="media-controls">
                    <button class="icon-btn" data-media="previous" title="Zurück">⏮</button>
                    <button class="icon-btn icon-btn--primary" data-media="play-pause" title="Abspielen / Pause">▶</button>
                    <button class="icon-btn" data-media="next" title="Weiter">⏭</button>
                </div>
            </div>
        </div>
    </div>
    <div class="ctrl-bars">
        <div class="ctrl-row">
            <button class="ctrl-mute" data-mute type="button" title="Stumm schalten">${ICON.speaker}</button>
            ${bar('step="1" data-volume', "", "Ton")}
            ${deviceChip("output", "Audio-Ausgabe")}
        </div>
        <div class="ctrl-row">
            <button class="ctrl-mute" data-mic-mute type="button" title="Mikrofon stumm schalten">${ICON.mic}</button>
            ${bar('step="1" data-mic', "", "Mikro")}
            ${deviceChip("input", "Mikrofon")}
        </div>
        <div class="ctrl-row ctrl-row--split">
            ${bar('step="5" data-brightness="0"', ICON.sun, "Links")}
            ${bar('step="5" data-brightness="1"', ICON.sun, "Rechts")}
        </div>
    </div>`;

const q = (ctx, sel) => ctx.body.querySelector(sel);

/** Paint a bar's fill + label from its input value (or null = unavailable). */
function paintBar(input, value) {
    const pill = input.closest(".ctrl-bar");
    if (value == null) {
        pill.querySelector(".ctrl-bar-value").textContent = "–";
        return;
    }
    input.disabled = false;
    input.value = value;
    pill.classList.remove("is-disabled");
    pill.style.setProperty("--val", value);
    pill.querySelector(".ctrl-bar-value").textContent = `${value}%`;
}

/** Fill a device select and its chip (icon + name of the current default). */
function paintDevices(select, devices) {
    const chip = select.closest(".ctrl-device");
    const list = devices || [];
    if (document.activeElement !== select) {
        select.innerHTML = list.map(d =>
            `<option value="${escapeHtml(d.name)}"${d.default ? " selected" : ""}>${escapeHtml(d.label)}</option>`).join("");
    }
    const current = list.find(d => d.default);
    select.disabled = list.length < 2;
    chip.classList.toggle("is-disabled", !current);
    chip.classList.toggle("is-single", list.length < 2);
    chip.querySelector(".ctrl-device-icon").innerHTML = ICON[current?.icon] || (select.dataset.device === "input" ? ICON.mic : ICON.speaker);
    chip.querySelector(".ctrl-device-name").textContent = current?.label || "–";
    chip.title = `${select.getAttribute("aria-label")}: ${current?.label || "keins"}`;
}

export default {
    id: "media",
    title: "Medien",
    zone: "inbox",
    span: 2,
    // Changes made in the dashboard update at once; this poll only catches changes made
    // elsewhere (next song, volume keys). Rare is enough: the progress bar runs locally,
    // and "show" reloads right away whenever you come back to the dashboard.
    refreshMs: (data) => (data?.media?.status === "Playing" ? 10_000 : 60_000),
    refreshOn: ["show"],

    load,

    render(ctx, data) {
        const { media, volume } = data;
        ctx.setMeta(media?.player ? escapeHtml(media.player) : "");
        ctx.root.classList.toggle("is-idle", !media);
        q(ctx, ".media-title").textContent = media?.title || "Nichts läuft";
        q(ctx, ".media-artist").textContent = media?.artist || "";
        q(ctx, '[data-media="play-pause"]').textContent = media?.status === "Playing" ? "⏸" : "▶";
        ctx.body.querySelectorAll("[data-media]").forEach(b => { b.disabled = !media; });

        // Cover: thumbnail + blurred card background in the song's colours.
        const cover = media?.art_url ? `url("${encodeURI(media.art_url)}")` : "";
        q(ctx, ".media-art").style.backgroundImage = cover;
        q(ctx, ".media-art").classList.toggle("has-art", Boolean(cover));
        ctx.root.style.setProperty("--cover", cover || "none");

        const slider = q(ctx, "[data-volume]");
        if (volume?.volume != null && document.activeElement !== slider) paintBar(slider, volume.volume);
        const mute = q(ctx, "[data-mute]");
        mute.innerHTML = volume?.muted ? ICON.muted : ICON.speaker;
        mute.classList.toggle("is-muted", Boolean(volume?.muted));
        mute.dataset.muted = volume?.muted ? "1" : "0";

        const micSlider = q(ctx, "[data-mic]");
        if (volume?.mic?.volume != null && document.activeElement !== micSlider) paintBar(micSlider, volume.mic.volume);
        const micMute = q(ctx, "[data-mic-mute]");
        micMute.innerHTML = volume?.mic?.muted ? ICON.micOff : ICON.mic;
        micMute.classList.toggle("is-muted", Boolean(volume?.mic?.muted));
        micMute.dataset.muted = volume?.mic?.muted ? "1" : "0";

        paintDevices(q(ctx, '[data-device="output"]'), data.devices?.outputs);
        paintDevices(q(ctx, '[data-device="input"]'), data.devices?.inputs);
        this.tick(ctx, data);
    },

    tick(ctx, { media, fetchedAt }) {
        const progress = q(ctx, ".media-progress-bar");
        if (!media?.length || media.position == null) {
            progress.style.width = "0";
            return;
        }
        const elapsed = media.status === "Playing" ? (Date.now() - fetchedAt) / 1000 : 0;
        progress.style.width = `${Math.min(100, ((media.position + elapsed) / media.length) * 100)}%`;
    },

    bind(ctx) {
        ctx.body.innerHTML = SKELETON;   // built once; render() only updates values

        ctx.body.addEventListener("click", async (e) => {
            const btn = e.target.closest("[data-media]");
            if (btn) {
                await sendMedia(btn.dataset.media);
                setTimeout(ctx.reload, 500);   // players need a moment to report the new track
            } else if (e.target.closest("[data-mute]")) {
                await setVolume({ muted: q(ctx, "[data-mute]").dataset.muted !== "1" });
                ctx.reload();
            } else if (e.target.closest("[data-mic-mute]")) {
                await setMic({ muted: q(ctx, "[data-mic-mute]").dataset.muted !== "1" });
                ctx.reload();
            }
        });

        let volumeTimer;
        ctx.body.addEventListener("input", (e) => {
            if (!e.target.matches("[data-volume], [data-mic], [data-brightness]")) return;
            paintBar(e.target, Number(e.target.value));
            if (e.target.matches("[data-volume], [data-mic]")) {
                const send = e.target.matches("[data-mic]") ? setMic : setVolume;
                clearTimeout(volumeTimer);
                volumeTimer = setTimeout(() => send({ value: Number(e.target.value) }), 120);
            }
        });

        // ddcutil needs ~1 s per change: apply brightness only when the drag ends.
        ctx.body.addEventListener("change", async (e) => {
            if (e.target.matches("[data-device]")) {
                const chip = e.target.closest(".ctrl-device");
                chip.classList.add("is-busy");
                try {
                    await setAudioDevice(e.target.dataset.device, e.target.value);
                } catch (err) {
                    showAlert("error", `Audiogerät: ${err.message}`);
                } finally {
                    chip.classList.remove("is-busy");
                    e.target.blur();
                    ctx.reload();   // volume/mute now belong to the new device
                }
                return;
            }
            if (!e.target.matches("[data-brightness]")) return;
            const pill = e.target.closest(".ctrl-bar");
            pill.classList.add("is-busy");
            try {
                const res = await setBrightness(Number(e.target.value), Number(e.target.dataset.brightness));
                if (!res.success) showAlert("error", res.message);
            } catch (err) {
                showAlert("error", `Helligkeit: ${err.message}`);
            } finally {
                pill.classList.remove("is-busy");
            }
        });

        // Brightness is slow to read, so only once per page load.
        fetchBrightness().then(({ left, right }) => {
            paintBar(q(ctx, '[data-brightness="0"]'), left);
            paintBar(q(ctx, '[data-brightness="1"]'), right);
        }).catch(() => {});
    },
};
