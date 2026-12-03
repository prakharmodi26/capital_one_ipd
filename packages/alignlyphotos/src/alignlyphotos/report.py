"""A single HTML file with a thumbnail and every rule's level and justification per photo.

Everything is inside the file (thumbnails included), so it can be emailed or opened offline.
"""

from __future__ import annotations

import base64
import html
from datetime import datetime
from pathlib import Path

from alignlyphotos import images

STYLE = """
body{font-family:system-ui,-apple-system,Segoe UI,sans-serif;margin:2rem auto;max-width:1100px;
color:#1b1f24;background:#fafafa;padding:0 1rem}
h1{font-size:1.4rem;margin:0 0 .25rem}.sub{color:#5b6470;margin:0 0 1.5rem}
.photo{display:flex;gap:1.25rem;background:#fff;border:1px solid #e3e6ea;border-radius:10px;
padding:1rem;margin-bottom:1rem}
.photo img{width:200px;height:200px;object-fit:cover;border-radius:6px;background:#eee;flex:none}
.body{flex:1;min-width:0}.name{font-weight:600;word-break:break-all}
.counts{margin:.35rem 0 .5rem;font-size:.95rem}.fail{color:#cf222e;font-weight:600}
.note{color:#5b6470;font-size:.9rem}
table{border-collapse:collapse;width:100%;font-size:.85rem}
td,th{text-align:left;padding:.3rem .4rem;border-top:1px solid #eef0f2;vertical-align:top}
th{color:#5b6470;font-weight:500}.level{white-space:nowrap;font-weight:600}
.misses{color:#cf222e}.mixed{color:#9a6700}.meets{color:#1a7f37}
.cannot_assess,.not_applicable{color:#5b6470;font-weight:400}.zero{color:#5b6470}
.foot{color:#5b6470;font-size:.85rem;margin-top:2rem}
"""
LABELS = {
    "meets": "Meets",
    "mixed": "Mixed",
    "misses": "Misses",
    "cannot_assess": "Can't assess",
    "not_applicable": "Not applicable",
}
ORDER = ["misses", "mixed", "meets", "cannot_assess", "not_applicable"]  # as the app groups them
NOTES = {
    "cannot_assess": "The photo doesn't show enough to judge these rules.",
    "not_applicable": "What these rules are about isn't in this photo.",
}


def why(rule) -> str:
    """The rule's justification, or the app's line for a rule the photo-kind check ruled out."""
    return rule.justification or f"This photo is not one of: {rule.applies_to}."


def write_html(rows: list[dict], path, *, title: str = "Brand photo check") -> None:
    """Write the report for rows from batch.check_many, in the order checked."""
    failed = sum(not r["ok"] for r in rows)
    sub = f"{len(rows)} photos"
    if failed:
        sub += f", {failed} could not be checked"
    sub += f". Made {datetime.now():%Y-%m-%d %H:%M}."
    parts = [
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>{html.escape(title)}</title><style>{STYLE}</style></head><body>",
        f"<h1>{html.escape(title)}</h1><p class='sub'>{html.escape(sub)}</p>",
        *(_photo(r) for r in rows),
        "<p class='foot'>Every level is a suggestion for a person to review, not a decision.</p>",
        "</body></html>",
    ]
    Path(path).write_text("\n".join(parts), encoding="utf-8")


def _thumbnail(photo: str) -> str:
    try:
        prepared = images.prepare(Path(photo).read_bytes())
        data = base64.b64encode(images.thumbnail_jpeg(prepared)).decode()
        return f"<img src='data:image/jpeg;base64,{data}' alt=''>"
    except Exception:  # noqa: BLE001  a missing or unreadable photo just has no thumbnail
        return "<img alt=''>"


def _photo(row: dict) -> str:
    name = html.escape(Path(row["photo"]).name)
    thumb = _thumbnail(row["photo"])
    if not row["ok"]:
        return (
            f"<div class='photo'>{thumb}<div class='body'><div class='name'>{name}</div>"
            f"<div class='counts fail'>Not checked</div>"
            f"<div class='note'>{html.escape(row['error'] or '')}</div></div></div>"
        )
    result = row["result"]
    counts = ", ".join(
        f"<span class='{level if result.count(level) else 'zero'}'>"
        f"{result.count(level)} {LABELS[level].lower()}</span>"
        for level in ("misses", "mixed", "meets")
    )
    lines = [
        f"<div class='photo'>{thumb}<div class='body'><div class='name'>{name}</div>",
        f"<div class='counts'>{counts}</div>",
        "<table><tr><th>Rule</th><th>Level</th><th>Justification</th></tr>",
    ]
    for r in sorted(result.rules, key=lambda r: ORDER.index(r.level) if r.level in ORDER else 9):
        lines.append(
            f"<tr><td>{html.escape(r.name)}</td>"
            f"<td class='level {r.level}'>{LABELS.get(r.level, html.escape(r.level))}</td>"
            f"<td>{html.escape(why(r))}</td></tr>"
        )
    lines.append("</table></div></div>")
    return "".join(lines)
