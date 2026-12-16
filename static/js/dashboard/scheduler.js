// One clock for all widgets: loads data when due, ticks countdowns every second,
// and pauses completely while the dashboard or the browser tab is hidden.

const TICK_MS = 1000;

export class Scheduler {
    constructor() {
        this.entries = new Map();   // id -> { widget, ctx, paint, data, nextAt, loading }
        this.handle = null;
        this.active = false;
        this.cardsVisible = true;   // false on other pages: only top-bar widgets keep running
    }

    setCardsVisible(visible) {
        this.cardsVisible = visible;
        if (visible) this._loop();   // catch up right away when returning to the dashboard
    }

    /** paint(data) draws the widget (render + card decoration, see dashboard/index.js). */
    add(widget, ctx, paint) {
        this.entries.set(widget.id, { widget, ctx, paint, data: undefined, nextAt: 0, loading: false });
    }

    start() {
        this.active = true;
        this._loop();
        clearInterval(this.handle);
        this.handle = setInterval(() => this._loop(), TICK_MS);
    }

    stop() {
        this.active = false;
        clearInterval(this.handle);
        this.handle = null;
    }

    /** Reload these widgets on the next tick (or right away if active). */
    refresh(ids) {
        for (const id of ids) {
            const entry = this.entries.get(id);
            if (entry) entry.nextAt = 0;
        }
        if (this.active) this._loop();
    }

    /** Reload every widget that subscribed to an event name ("command", "mail"). */
    refreshOn(eventName) {
        const ids = [...this.entries.values()]
            .filter(e => e.widget.refreshOn?.includes(eventName))
            .map(e => e.widget.id);
        this.refresh(ids);
    }

    data(id) {
        return this.entries.get(id)?.data;
    }

    /** Store data a widget got from an action response (no extra request). */
    set(id, data) {
        const entry = this.entries.get(id);
        if (entry) entry.data = data;
    }

    /** refreshMs may be a number or a function of the last data (e.g. faster while music plays);
     *  Infinity = load once, then only on ctx.reload() / refreshOn events. */
    _interval(widget, data) {
        const ms = typeof widget.refreshMs === "function" ? widget.refreshMs(data) : widget.refreshMs;
        return ms ?? 60_000;
    }

    _loop() {
        if (!this.active || document.hidden) return;
        const now = Date.now();
        for (const entry of this.entries.values()) {
            if (!this.cardsVisible && !entry.widget.mount) continue;
            if (now >= entry.nextAt && !entry.loading) this._load(entry);
            else if (entry.widget.tick && entry.data !== undefined) entry.widget.tick(entry.ctx, entry.data);
        }
    }

    async _load(entry) {
        const { widget, ctx } = entry;
        entry.loading = true;
        try {
            entry.data = await widget.load();
            ctx.setError(null);
            entry.paint(entry.data);
        } catch (err) {
            // Keep showing the last good data; only show an error if there is none.
            if (entry.data === undefined) ctx.setError(`${widget.title}: nicht erreichbar`);
        } finally {
            entry.loading = false;
            entry.nextAt = Date.now() + this._interval(widget, entry.data);
        }
    }
}
