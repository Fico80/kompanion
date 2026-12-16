// Minimal, safe Markdown renderer for notes. Everything is escaped first;
// only a small set of formatting is turned back into HTML.

import { escapeHtml } from "./html.js";

function inline(text) {
    return escapeHtml(text)
        .replace(/`([^`]+)`/g, "<code>$1</code>")
        .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
        .replace(/(^|[^*])\*([^*\s][^*]*)\*/g, "$1<em>$2</em>")
        .replace(/\[\[([^\]]+)\]\]/g, '<span class="note-link">$1</span>');
}

export function renderMarkdown(source) {
    const out = [];
    let list = null;   // "ul" | "ol" | null

    const closeList = () => {
        if (list) out.push(`</${list}>`);
        list = null;
    };

    for (const raw of String(source ?? "").split("\n")) {
        const line = raw.trimEnd();
        let m;
        if ((m = line.match(/^(#{1,4})\s+(.*)$/))) {
            closeList();
            const level = Math.min(m[1].length + 1, 5);   // h2..h5 inside the card
            out.push(`<h${level}>${inline(m[2])}</h${level}>`);
        } else if ((m = line.match(/^\s*[-*]\s+(.*)$/))) {
            if (list !== "ul") { closeList(); out.push("<ul>"); list = "ul"; }
            out.push(`<li>${inline(m[1])}</li>`);
        } else if ((m = line.match(/^\s*\d+[.)]\s+(.*)$/))) {
            if (list !== "ol") { closeList(); out.push("<ol>"); list = "ol"; }
            out.push(`<li>${inline(m[1])}</li>`);
        } else if (/^---+$/.test(line)) {
            closeList();
            out.push("<hr>");
        } else if (!line.trim()) {
            closeList();
        } else {
            closeList();
            out.push(`<p>${inline(line)}</p>`);
        }
    }
    closeList();
    return out.join("\n");
}
