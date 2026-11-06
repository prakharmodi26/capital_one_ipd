// Tiny Markdown renderer for the guideline preview (headings, bullets, bold, italics, code).
// Ported from prototype/static/index.html. All text is HTML-escaped before any tag is added,
// so guideline text (untrusted input) can't inject markup into the returned string.

const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" };
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ESCAPES[c]);

function inlineMd(t) {
  return esc(t)
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>")
    .replace(/(^|[^*])\*([^*\s][^*]*)\*/g, "$1<i>$2</i>");
}

export function renderMd(text) {
  const out = [];
  let list = false;
  let para = [];
  const flush = () => {
    if (para.length) out.push("<p>" + inlineMd(para.join(" ")) + "</p>");
    para = [];
  };
  const closeList = () => {
    if (list) {
      out.push("</ul>");
      list = false;
    }
  };
  for (const line of text.split(/\r?\n/)) {
    let m;
    if ((m = line.match(/^(#{1,3})\s+(.*)$/))) {
      flush();
      closeList();
      out.push(`<h${m[1].length}>${inlineMd(m[2])}</h${m[1].length}>`);
    } else if ((m = line.match(/^\s*[-*]\s+(.*)$/))) {
      flush();
      if (!list) {
        out.push("<ul>");
        list = true;
      }
      out.push("<li>" + inlineMd(m[1]) + "</li>");
    } else if (!line.trim()) {
      flush();
      closeList();
    } else {
      closeList();
      para.push(line.trim());
    }
  }
  flush();
  closeList();
  return out.join("");
}
