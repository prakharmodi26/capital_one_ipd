"""A single HTML file with a thumbnail, the brand match score and the reasons for every photo.

Everything is inside the file (thumbnails included), so it can be emailed or opened offline.
"""

from __future__ import annotations

import base64
import html
from datetime import datetime
from pathlib import Path

from brandcheck import images

STYLE = """
body{font-family:system-ui,-apple-system,Segoe UI,sans-serif;margin:2rem auto;max-width:1100px;
color:#1b1f24;background:#fafafa;padding:0 1rem}
h1{font-size:1.4rem;margin:0 0 .25rem}.sub{color:#5b6470;margin:0 0 1.5rem}
.photo{display:flex;gap:1.25rem;background:#fff;border:1px solid #e3e6ea;border-radius:10px;
padding:1rem;margin-bottom:1rem}
.photo img{width:200px;height:200px;object-fit:cover;border-radius:6px;background:#eee;flex:none}
.body{flex:1;min-width:0}.name{font-weight:600;word-break:break-all}
.score{font-size:2rem;font-weight:700;margin:.25rem 0}
.high{color:#1a7f37}.mid{color:#9a6700}.low{color:#cf222e}.fail{color:#cf222e}
.note{color:#5b6470;font-size:.9rem}.miss{color:#cf222e;font-size:.9rem;margin:.15rem 0}
details{margin-top:.5rem}summary{cursor:pointer;color:#0969da}
table{border-collapse:collapse;width:100%;font-size:.85rem;margin-top:.5rem}
td,th{text-align:left;padding:.3rem .4rem;border-top:1px solid #eef0f2;vertical-align:top}
th{color:#5b6470;font-weight:500}.num{white-space:nowrap}
.foot{color:#5b6470;font-size:.85rem;margin-top:2rem}
"""


def write_html(rows: list[dict], path, *, title: str = "Brand photo check") -> None:
    """Write the report for rows from batch.check_many. Best score first, failures last."""
    ok = [r for r in rows if r["ok"]]
    failed = [r for r in rows if not r["ok"]]
    ok.sort(key=lambda r: -(_score(r) if _score(r) is not None else -1))
    scores = [_score(r) for r in ok if _score(r) is not None]
    sub = f"{len(rows)} photos"
    if scores:
        sub += f", average brand match {round(sum(scores) / len(scores))}%"
    if failed:
        sub += f", {len(failed)} could not be scored"
    sub += f". Made {datetime.now():%Y-%m-%d %H:%M}."

    parts = [
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>{html.escape(title)}</title><style>{STYLE}</style></head><body>",
        f"<h1>{html.escape(title)}</h1><p class='sub'>{html.escape(sub)}</p>",
    ]
    parts += [_photo(r) for r in ok + failed]
    parts.append(
        "<p class='foot'>Scores are suggestions for a person to review, not a decision. "
        "Confidence is how sure the model was of each score, not how accurate it is.</p>"
    )
    parts.append("</body></html>")
    Path(path).write_text("\n".join(parts), encoding="utf-8")


def _score(row):
    bs = row["result"]["brand_score"] if row["ok"] else None
    return bs["score"] if bs else None


def _thumbnail(photo: str) -> str:
    try:
        prepared = images.prepare(Path(photo).read_bytes())
        data = base64.b64encode(images.thumbnail_jpeg(prepared)).decode()
        return f"<img src='data:image/jpeg;base64,{data}' alt=''>"
    except Exception:  # noqa: BLE001  a missing or unreadable photo just has no thumbnail
        return "<img alt=''>"


def _band(score, capped=False):
    """Colour for a score. A capped score is never green: a must-pass rule was missed."""
    if score is None:
        return "fail"
    if score >= 80 and not capped:
        return "high"
    return "mid" if score >= 60 else "low"


def _photo(row: dict) -> str:
    name = html.escape(Path(row["photo"]).name)
    thumb = _thumbnail(row["photo"])
    if not row["ok"]:
        return (
            f"<div class='photo'>{thumb}<div class='body'><div class='name'>{name}</div>"
            f"<div class='score fail'>Not scored</div>"
            f"<div class='note'>{html.escape(row['error'] or '')}</div></div></div>"
        )
    result = row["result"]
    bs = result["brand_score"] or {}
    score = bs.get("score")
    lines = [
        f"<div class='photo'>{thumb}<div class='body'><div class='name'>{name}</div>",
        f"<div class='score {_band(score)}'>{'not scored' if score is None else f'{score}%'}</div>",
    ]
    if bs.get("capped"):
        lines.append(
            f"<div class='note'>Capped from {bs['uncapped_score']}% because a must-pass "
            "rule was not fully met.</div>"
        )
    for miss in bs.get("must_pass_misses", []):
        name = html.escape(miss["name"])
        lines.append(f"<div class='miss'>Must-pass missed: {name} ({miss['score']})</div>")
    if result.get("summary"):
        lines.append(
            f"<div class='note'>{html.escape(result['summary']['content_description'])}</div>"
        )
    lines.append("<details><summary>All rules</summary><table>")
    lines.append("<tr><th>Rule</th><th>Score</th><th>Confidence</th><th>Evidence</th></tr>")
    for a in sorted(result["answers"], key=lambda a: (a["score"] is None, a["score"] or 0)):
        conf = "" if a["confidence"] is None else f"{a['confidence']:.0%}"
        label = html.escape(a["name"]) + (" <b>(must-pass)</b>" if a["must_pass"] else "")
        lines.append(
            f"<tr><td>{label}</td><td class='num'>{html.escape(str(a['answer']))}</td>"
            f"<td class='num'>{conf}</td><td>{html.escape(a['evidence'])}</td></tr>"
        )
    lines.append("</table></details></div></div>")
    return "".join(lines)
