// Weather for the configured location (WEATHER_LOCATION), cached 10 min in the backend.

import { fetchWeather } from "../api.js";
import { escapeHtml } from "../lib/html.js";

export default {
    id: "weather",
    title: "Wetter",
    zone: "now",
    refreshMs: 10 * 60_000,

    load: fetchWeather,

    render(ctx, { weather }) {
        if (!weather) {
            ctx.body.innerHTML = '<div class="empty-history">Nicht verfügbar.</div>';
            return;
        }
        ctx.setMeta(escapeHtml(weather.city));
        ctx.body.innerHTML = `
            <div class="weather-main">
                <span class="weather-temp">${weather.temp}°</span>
                <span class="weather-desc">${escapeHtml(weather.description)}</span>
            </div>
            <span class="weather-meta">${weather.min}° / ${weather.max}° · gefühlt ${weather.feels_like}° · Wind ${weather.wind} km/h</span>`;
    },
};
