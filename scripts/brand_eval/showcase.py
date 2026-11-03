# /// script
# requires-python = ">=3.12"
# dependencies = ["pandas>=2.2", "pillow>=10.4", "numpy>=2.0", "opencv-python-headless>=4.10", "scikit-image>=0.24"]
# ///
"""Build a one-page showcase of the flaw tests, with example photos embedded.

Reads the stored results (report.py must have run) and writes a single
self-contained HTML file. It embeds Capital One photos, so it is written to
data/brand_eval/ (gitignored) and is not for publishing without permission.
Unsplash photos are never embedded; that experiment appears as numbers only.

Output:
  data/brand_eval/showcase.html

Run from the repo root:
  uv run scripts/brand_eval/showcase.py
"""

import base64
import html
import io
import json
import sys
from pathlib import Path

import pandas as pd
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
import guideline as guideline_md  # noqa: E402
import policy  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).parent
WORK = REPO_ROOT / "data" / "brand_eval"
UNSPLASH = REPO_ROOT / "data" / "unsplash_work"
OUT = WORK / "showcase.html"

SHOWCASE_BASE = "il-std-ph-6"  # Capital One's "maximize natural light" Do photo; a typical, not best, result
REJECTED_EXAMPLES = ["still_life_2", "environments_5", "brand_gallery_16"]
METHODS = ["code only", "qwen + rules only", "full pipeline"]
METHOD_LABEL = {"code only": "Code only", "qwen + rules only": "Model + rules", "full pipeline": "Full pipeline"}
EDITS = {  # edit -> (name, how it was made, element that should fail)
    "underexposed": ("Too dark", "Brightness cut to 45%", "exposure"),
    "teal_cast": ("Teal color cast", "Red pulled down, blue-green pushed up", "lighting"),
    "harsh_contrast": ("Harsh contrast", "Contrast nearly doubled", "lighting"),
    "oversaturated": ("Oversaturated", "Color saturation more than doubled", "color"),
    "heavy_blur": ("Heavy blur", "Blur across the whole photo", "sharpness"),
    "doodle_overlay": ("Doodles on top", "Drawn stars and lines over the photo", "no_illustration_overlay"),
    "fisheye": ("Fisheye distortion", "Lens-style bulge that bends straight lines", "perspective"),
}


def thumb(path: Path, width: int = 420) -> str:
    image = Image.open(path).convert("RGB")
    image.thumbnail((width, width * 2))
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=80)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode()


def esc(text) -> str:
    return html.escape(str(text))


def records() -> dict:
    out = {}
    with (WORK / "pipeline_results.jsonl").open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r.get("prompt_version") == "v2" and r["set"] in ("main", "unseen"):
                out[r["stem"]] = r
    return out


def outcome(row: pd.Series, expected: str) -> tuple[str, str]:
    """(css class, plain-language result) for one edited copy."""
    failed = set(str(row["failed"]).split(", ")) if pd.notna(row["failed"]) else set()
    if row["verdict"] == policy.ALIGNED:
        return "missed", "Missed: approved as on-brand"
    if expected in failed:
        return "right", "Caught on the broken rule"
    unclear = set(str(row["unclear"]).split(", ")) if pd.notna(row["unclear"]) else set()
    if expected in unclear:
        return "partial", "Caught by the code measurements, not the model"
    return "partial", "Caught, but by other rules"


def verdict_pill(verdict: str) -> str:
    kind = {policy.ALIGNED: "ok", policy.REVIEW: "warn", policy.NOT_ALIGNED: "bad"}[verdict]
    label = {policy.ALIGNED: "Aligned", policy.REVIEW: "Needs review", policy.NOT_ALIGNED: "Not aligned"}[verdict]
    return f'<span class="pill pill-{kind}">{label}</span>'


def flaw_gallery(rows: pd.DataFrame, recs: dict, names: dict) -> str:
    full = rows[rows["method"] == "full pipeline"]
    base = full[(full["stem"] == SHOWCASE_BASE) & (full["group"] == "Capital One 32 (fit)")].iloc[0]
    cards = [f"""
      <figure class="shot shot-original">
        <img src="{thumb(WORK / 'images' / f'{SHOWCASE_BASE}.jpg')}" alt="Capital One example photo, unedited">
        <figcaption>
          <div class="shot-title">Original</div>
          <div class="shot-how">Capital One's own "Do" example for natural light</div>
          {verdict_pill(base['verdict'])}
        </figcaption>
      </figure>"""]
    for edit, (name, how, expected) in EDITS.items():
        stem = f"{SHOWCASE_BASE}__{edit}"
        row = full[full["stem"] == stem].iloc[0]
        kind, text = outcome(row, expected)
        evidence = next(e for e in recs[stem]["elements"] if e["id"] == expected)
        cards.append(f"""
      <figure class="shot">
        <img src="{thumb(WORK / 'unseen' / 'edits' / f'{stem}.jpg')}" alt="{esc(name)} version of the example photo">
        <figcaption>
          <div class="shot-title">{esc(name)}</div>
          <div class="shot-how">{esc(how)}. Should break: <b>{esc(names[expected])}</b></div>
          <div class="shot-result">{verdict_pill(row['verdict'])}<span class="result result-{kind}">{esc(text)}</span></div>
          <blockquote>Model on "{esc(names[expected])}": {esc(evidence['evidence'])}</blockquote>
        </figcaption>
      </figure>""")
    return "".join(cards)


def catch_chart(edits: pd.DataFrame) -> str:
    unseen = edits[edits["group"] == "edited unseen photos"]
    table = unseen.pivot_table(index="edit", columns="method", values="caught_when_base_aligned")
    order = table["full pipeline"].sort_values(ascending=False).index
    rows = []
    for edit in order:
        bars = []
        for i, method in enumerate(METHODS):
            value = table.loc[edit, method]
            bars.append(f"""<div class="bar-row"><span class="bar-label">{METHOD_LABEL[method]}</span>
              <span class="bar-track"><span class="bar bar-{i + 1}" style="width:{value * 100:.0f}%"></span></span>
              <span class="bar-value">{value:.0%}</span></div>""")
        rows.append(f'<div class="flaw-row"><div class="flaw-name">{esc(EDITS[edit][0])}</div><div class="bars">{"".join(bars)}</div></div>')
    bases = unseen.groupby("method")["clean_bases"].first()
    note = ", ".join(f"{METHOD_LABEL[m]} {int(bases[m])}" for m in METHODS)
    return f'<div class="chart">{"".join(rows)}</div><p class="note">Share of flawed copies flagged (needs review or not aligned), counting only photos the same method passed before editing. Clean photos per method: {note}.</p>'


def matrix(rows: pd.DataFrame, method: str) -> str:
    part = rows[(rows["group"] == "Capital One 32 (fit)") & (rows["method"] == method) & (rows["repeat"] == 1)]
    head = "".join(f"<th>{v}</th>" for v in ["Aligned", "Needs review", "Not aligned"])
    body = ""
    for truth in ("Do", "Don't"):
        sub = part[part["truth"] == truth]
        cells = ""
        for verdict in [policy.ALIGNED, policy.REVIEW, policy.NOT_ALIGNED]:
            n = int((sub["verdict"] == verdict).sum())
            good = (truth == "Do" and verdict == policy.ALIGNED) or (truth == "Don't" and verdict != policy.ALIGNED)
            cells += f'<td class="{"cell-good" if good and n else "cell-bad" if n else ""}">{n}</td>'
        body += f"<tr><th>{truth} ({len(sub)})</th>{cells}</tr>"
    return f'<div class="matrix"><h3>{METHOD_LABEL[method]}</h3><table><tr><th></th>{head}</tr>{body}</table></div>'


def unseen_section(rows: pd.DataFrame, names: dict) -> str:
    part = rows[rows["group"] == "unseen on-brand photos"]
    bars = []
    for method in METHODS:
        sub = part[part["method"] == method]
        shares = [(v, (sub["verdict"] == v).mean()) for v in [policy.ALIGNED, policy.REVIEW, policy.NOT_ALIGNED]]
        segs = "".join(f'<span class="seg seg-{k}" style="width:{s * 100:.1f}%" title="{s:.0%}">{f"{s:.0%}" if s >= 0.1 else ""}</span>'
                       for (v, s), k in zip(shares, ["ok", "warn", "bad"]))
        bars.append(f'<div class="stack-row"><span class="bar-label">{METHOD_LABEL[method]}</span><span class="stack">{segs}</span></div>')
    full = part[part["method"] == "full pipeline"].set_index("stem")
    examples = []
    for stem in REJECTED_EXAMPLES:
        r = full.loc[stem]
        failed = (", ".join(names.get(i, i) for i in str(r["failed"]).split(", "))
                  if pd.notna(r["failed"]) else "measurement limits")
        examples.append(f"""<figure class="mini"><img src="{thumb(WORK / 'unseen' / 'tiles' / f'{stem}.jpg', 300)}" alt="On-brand Capital One photo {esc(stem)}">
          <figcaption>{verdict_pill(r['verdict'])}<span class="mini-why">Flagged on: {esc(failed)}</span></figcaption></figure>""")
    return f"""
      <div class="legend"><span><i class="dot dot-ok"></i>Aligned</span><span><i class="dot dot-warn"></i>Needs review</span><span><i class="dot dot-bad"></i>Not aligned</span></div>
      <div class="stack-chart">{"".join(bars)}</div>
      <div class="minis">{"".join(examples)}</div>"""


def unsplash_table() -> str:
    path = UNSPLASH / "variant_scores_v1.jsonl"
    if not path.exists():
        return '<p class="note">Stock-photo results are not available on this machine.</p>'
    manifest = pd.read_csv(UNSPLASH / "variants.csv")
    with path.open(encoding="utf-8") as f:
        recs = [json.loads(line) for line in f if line.strip()]
    rows = [{"variant_id": r["variant_id"], "photo_id": r["photo_id"], "flaw": r["flaw"], "severity": r["severity"],
             **{k: v["score"] for k, v in r["elements"].items()}} for r in recs]
    d = pd.DataFrame(rows)
    d = d[d["variant_id"].isin(manifest["variant_id"])].drop_duplicates("variant_id", keep="last")
    original = d[d["flaw"] == "original"].set_index("photo_id")
    target = {"blur": ("Blur", "sharpness"), "noise": ("Noise", "sharpness"), "underexposed": ("Too dark", "contrast_brightness"),
              "overexposed": ("Too bright", "contrast_brightness"), "washed_out_color": ("Washed-out color", "color"),
              "bad_crop": ("Bad crop", "composition")}
    body = ""
    for flaw, (name, element) in target.items():
        cells = ""
        for severity in ("mild", "strong"):
            g = d[(d["flaw"] == flaw) & (d["severity"] == severity)]
            change = g.set_index("photo_id")[element] - original.loc[g["photo_id"], element].to_numpy()
            cells += f"<td>{(change <= -1).mean():.0%}</td>"
        body += f"<tr><th>{name}</th>{cells}</tr>"
    n = d["photo_id"].nunique()
    return f"""<table class="simple"><tr><th>Flaw</th><th>Mild</th><th>Strong</th></tr>{body}</table>
      <p class="note">{n} stock photos, each copied with one flaw at two strengths. Cell: share of copies where the model's 1–5 score for the affected quality dropped by at least a point. An unchanged re-saved copy controls for run-to-run noise. Photos not shown: the dataset's terms don't allow publishing them.</p>"""


CSS = """
:root {
  /* Layout: one reading column; galleries break out into a wider grid. */
  --bg: #f7f7f4; --surface: #ffffff; --fg: #1b1d22; --muted: #5d6069; --line: #e2e2dc;
  --accent: #2f5bd3; --good: #0f7a3d; --good-soft: #e3f3e8; --warn: #8a5a00; --warn-soft: #fbefd5;
  --bad: #b3261e; --bad-soft: #fbe5e3; --s1: #2a78d6; --s2: #eb6834; --s3: #1baf7a;
  --seg-ok: #0ca30c; --seg-warn: #fab219; --seg-bad: #d03b3b;
  --display: "Fraunces", Georgia, serif; --body: "IBM Plex Sans", system-ui, sans-serif; --mono: "IBM Plex Mono", ui-monospace, monospace;
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --bg: #15161a; --surface: #1d1f24; --fg: #ecebe6; --muted: #a3a59f; --line: #30323a; --accent: #8fa8ff;
  --good: #6fd39a; --good-soft: #17301f; --warn: #f1c26a; --warn-soft: #33290f; --bad: #ff8a80; --bad-soft: #3a1a18;
  --s1: #3987e5; --s2: #d95926; --s3: #199e70; color-scheme: dark; } }
:root[data-theme="dark"] {
  --bg: #15161a; --surface: #1d1f24; --fg: #ecebe6; --muted: #a3a59f; --line: #30323a; --accent: #8fa8ff;
  --good: #6fd39a; --good-soft: #17301f; --warn: #f1c26a; --warn-soft: #33290f; --bad: #ff8a80; --bad-soft: #3a1a18;
  --s1: #3987e5; --s2: #d95926; --s3: #199e70; color-scheme: dark; }
body { background: var(--bg); color: var(--fg); font: 16px/1.55 var(--body); }
main { max-width: 1120px; margin: 0 auto; padding-block: 2.5rem 4rem;
  padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px));
  display: grid; gap: 3.5rem; }
h1, h2 { font-family: var(--display); font-weight: 600; text-wrap: balance; margin: 0; }
h1 { font-size: clamp(2rem, 4.5vw, 3rem); line-height: 1.1; }
h2 { font-size: 1.6rem; }
h3 { font-size: 1rem; margin: 0; }
p { margin: 0; max-width: 68ch; }
section { display: grid; gap: 1.25rem; min-width: 0; }
.eyebrow { font: 600 0.75rem/1 var(--mono); letter-spacing: 0.08em; text-transform: uppercase; color: var(--muted); }
.lede { font-size: 1.1rem; color: var(--muted); }
.note { font-size: 0.85rem; color: var(--muted); }
.sets { display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 1rem; }
.set { background: var(--surface); border: 1px solid var(--line); border-radius: 10px; padding: 1.1rem 1.2rem; display: grid; gap: 0.4rem; }
.set-n { font: 600 2rem/1 var(--display); font-variant-numeric: tabular-nums; }
.set-what { font-weight: 600; }
.set-why { color: var(--muted); font-size: 0.92rem; }
.gallery { display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 1.1rem; }
.shot { margin: 0; background: var(--surface); border: 1px solid var(--line); border-radius: 10px; overflow: hidden; display: grid; grid-template-rows: auto 1fr; }
.shot img { width: 100%; aspect-ratio: 4 / 3; object-fit: cover; display: block; }
.shot figcaption { padding: 0.85rem 0.95rem 1rem; display: grid; gap: 0.5rem; align-content: start; }
.shot-original { outline: 2px solid var(--accent); outline-offset: -2px; }
.shot-title { font-weight: 600; }
.shot-how { font-size: 0.85rem; color: var(--muted); }
.shot-result { display: flex; flex-wrap: wrap; gap: 0.4rem; align-items: center; }
blockquote { margin: 0; font-size: 0.82rem; color: var(--muted); border-left: 2px solid var(--line); padding-left: 0.6rem; }
.pill { font: 600 0.72rem/1 var(--mono); letter-spacing: 0.03em; padding: 0.3rem 0.5rem; border-radius: 4px; white-space: nowrap; }
.pill-ok { background: var(--good-soft); color: var(--good); }
.pill-warn { background: var(--warn-soft); color: var(--warn); }
.pill-bad { background: var(--bad-soft); color: var(--bad); }
.result { font-size: 0.82rem; font-weight: 600; }
.result-right { color: var(--good); } .result-partial { color: var(--warn); } .result-missed { color: var(--bad); }
.chart { display: grid; gap: 1rem; background: var(--surface); border: 1px solid var(--line); border-radius: 10px; padding: 1.2rem; }
.flaw-row { display: grid; grid-template-columns: 9.5rem 1fr; gap: 1rem; align-items: center; }
.flaw-name { font-weight: 600; font-size: 0.95rem; }
.bars { display: grid; gap: 0.3rem; min-width: 0; }
.bar-row, .stack-row { display: grid; grid-template-columns: 7.5rem 1fr 3rem; gap: 0.6rem; align-items: center; font-size: 0.82rem; }
.stack-row { grid-template-columns: 7.5rem 1fr; }
.bar-label { color: var(--muted); }
.bar-track { height: 10px; background: var(--line); border-radius: 0 4px 4px 0; overflow: hidden; }
.bar { display: block; height: 100%; border-radius: 0 4px 4px 0; }
.bar-1 { background: var(--s1); } .bar-2 { background: var(--s2); } .bar-3 { background: var(--s3); }
.bar-value { font: 0.82rem var(--mono); font-variant-numeric: tabular-nums; text-align: right; }
.stack-chart { display: grid; gap: 0.6rem; background: var(--surface); border: 1px solid var(--line); border-radius: 10px; padding: 1.2rem; }
.stack { display: flex; height: 26px; gap: 2px; }
.seg { display: grid; place-items: center; font: 600 0.75rem var(--mono); color: #fff; }
.seg-ok { background: var(--seg-ok); } .seg-warn { background: var(--seg-warn); color: #1b1d22; } .seg-bad { background: var(--seg-bad); }
.legend { display: flex; flex-wrap: wrap; gap: 1rem; font-size: 0.82rem; color: var(--muted); }
.dot { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 0.35rem; vertical-align: -1px; }
.dot-ok { background: var(--seg-ok); } .dot-warn { background: var(--seg-warn); } .dot-bad { background: var(--seg-bad); }
.minis { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 1rem; }
.mini { margin: 0; display: grid; gap: 0.45rem; align-content: start; }
.mini img { width: 100%; aspect-ratio: 4 / 3; object-fit: cover; border-radius: 8px; display: block; }
.mini figcaption { display: flex; flex-wrap: wrap; gap: 0.4rem; align-items: center; font-size: 0.8rem; color: var(--muted); }
.matrices { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 1rem; }
.matrix { background: var(--surface); border: 1px solid var(--line); border-radius: 10px; padding: 1rem; display: grid; gap: 0.6rem; overflow-x: auto; }
table { border-collapse: collapse; font-size: 0.85rem; font-variant-numeric: tabular-nums; }
th, td { padding: 0.4rem 0.55rem; text-align: center; border-bottom: 1px solid var(--line); }
th { font-weight: 600; color: var(--muted); font-size: 0.75rem; }
tr th:first-child { text-align: left; }
.cell-good { color: var(--good); font-weight: 700; } .cell-bad { color: var(--bad); font-weight: 700; }
.simple { background: var(--surface); border: 1px solid var(--line); border-radius: 10px; max-width: 420px; }
.takeaways { display: grid; gap: 0.75rem; padding: 0; margin: 0; list-style: none; }
.takeaways li { background: var(--surface); border: 1px solid var(--line); border-radius: 10px; padding: 0.9rem 1.1rem; max-width: 72ch; }
.takeaways b { display: block; margin-bottom: 0.2rem; }
@media (max-width: 560px) { .flaw-row { grid-template-columns: 1fr; gap: 0.4rem; } .bar-row { grid-template-columns: 6.5rem 1fr 2.6rem; } }
"""


def main() -> None:
    rows = pd.read_csv(WORK / "photo_results.csv")
    edits = pd.read_csv(WORK / "edits.csv")
    recs = records()
    g = guideline_md.load(HERE / "guidelines" / "capital_one.md")
    names = {e.id: e.name for e in g.elements}
    counts = {
        "labeled": rows[(rows["group"] == "Capital One 32 (fit)") & (rows["method"] == "full pipeline")]["stem"].nunique(),
        "unseen": rows[rows["group"] == "unseen on-brand photos"]["stem"].nunique(),
        "edits": rows[rows["group"].str.startswith("edited") & (rows["method"] == "full pipeline")]["stem"].nunique(),
    }
    unseen_full = rows[(rows["group"] == "unseen on-brand photos") & (rows["method"] == "full pipeline")]
    rejected = (unseen_full["verdict"] == policy.NOT_ALIGNED).mean()

    page = f"""<title>Brand Check Flaw Tests</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,600&family=IBM+Plex+Mono:wght@400;600&family=IBM+Plex+Sans:wght@400;600&display=swap">
<style>{CSS}</style>
<main>
  <header style="display:grid;gap:0.9rem">
    <span class="eyebrow">Capital One brand check · testing</span>
    <h1>Can it tell an off-brand photo from an on-brand one?</h1>
    <p class="lede">We broke Capital One's own photos on purpose, one rule at a time, and checked whether the pipeline noticed. We also ran it on on-brand photos it had never seen, to check it doesn't reject good work.</p>
  </header>

  <section>
    <span class="eyebrow">Three test sets</span>
    <div class="sets">
      <div class="set"><span class="set-n">{counts['labeled']}</span><span class="set-what">Capital One Do/Don't examples</span>
        <span class="set-why">Capital One labeled these, so they show directly how often the pipeline agrees. Cropped from the brand portal so the check and X marks don't give away the answer.</span></div>
      <div class="set"><span class="set-n">{counts['unseen']}</span><span class="set-what">On-brand photos from the portal</span>
        <span class="set-why">Capital One presents these as on-brand, and nothing was tuned on them. All of them should pass.</span></div>
      <div class="set"><span class="set-n">{counts['edits']}</span><span class="set-what">Copies with one flaw added</span>
        <span class="set-why">7 flaws applied to 60 good photos. We made each flaw, so we know exactly which rule it breaks.</span></div>
    </div>
  </section>

  <section>
    <span class="eyebrow">One photo, seven flaws</span>
    <h2>What the pipeline said about each flaw</h2>
    <p>Each card shows the verdict, whether the broken rule was the one flagged, and the model's own sentence about that rule. This photo is a typical result, not the best one.</p>
    <div class="gallery">{flaw_gallery(rows, recs, names)}</div>
  </section>

  <section>
    <span class="eyebrow">Across 45 unseen photos</span>
    <h2>How often each flaw is caught</h2>
    <p>The code measurements and the model catch different flaws, so the full pipeline, which uses both, catches the most. Fisheye distortion is the clear gap.</p>
    {catch_chart(edits)}
  </section>

  <section>
    <span class="eyebrow">The other side of the test</span>
    <h2>Good photos it wrongly rejected</h2>
    <p>On Capital One's own on-brand photos, the full pipeline rejected {rejected:.0%}. Two causes: our guideline text read still lifes and landscapes as off-mission, and the code's cutoffs, set from only 32 examples, were too tight for darker, richer photos.</p>
    {unseen_section(rows, names)}
  </section>

  <section>
    <span class="eyebrow">Capital One's labeled examples</span>
    <h2>Agreement with Capital One's Do/Don't labels</h2>
    <p>Green cells agree with Capital One's label; red cells don't. These photos were also used to set the code's cutoffs, so these numbers are optimistic.</p>
    <div class="matrices">{''.join(matrix(rows, m) for m in METHODS)}</div>
  </section>

  <section>
    <span class="eyebrow">Earlier test on stock photos</span>
    <h2>Does the model notice a flaw at all?</h2>
    <p>Before using brand rules, we checked whether the model's general photo-quality scores react to simple flaws. They react to strong flaws but mostly miss mild ones.</p>
    {unsplash_table()}
  </section>

  <section>
    <span class="eyebrow">What we learned</span>
    <ul class="takeaways">
      <li><b>The model sees what the code can't.</b> Blur, doodles and color casts are caught for the right reason, with a sentence a reviewer can check.</li>
      <li><b>The code sees what the model misses.</b> Oversaturation and harsh contrast are mostly caught by pixel measurements; the model called most of them natural.</li>
      <li><b>Distortion needs a new approach.</b> Fisheye copies were usually described as eye level.</li>
      <li><b>Strictness is the next fix.</b> Rewording the brand-fit rule and loosening the cutoffs should cut wrong rejections; the same three test sets will measure it.</li>
    </ul>
  </section>
</main>
"""
    OUT.write_text(page, encoding="utf-8")
    print(f"Wrote {OUT} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
