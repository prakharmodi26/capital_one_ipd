# /// script
# requires-python = ">=3.12"
# dependencies = ["pandas>=2.2"]
# ///
"""Pick base photos for the flawed-copy experiment and show them in a browser.

Picks PER_CATEGORY photos for each of people, landscape, and still_life (using
Qwen's category from score_elements.py), favoring photos that scored 4 or 5 on
the elements we plan to damage, so there is room for scores to drop. Also shows
ALTERNATES extra photos per category so you can swap any you don't like.

Needs data/unsplash_work/element_scores.csv and images/ from score_elements.py.

Outputs (in data/unsplash_work/, which Git ignores):
  base_photos.csv    the chosen photos (used by the next script)
  base_photos.html   a gallery of chosen photos and alternates; open it in a browser

To swap photos: add IDs to EXCLUDE_IDS (never pick) or INCLUDE_IDS (always pick),
then run again.

Run from the repo root:
  uv run scripts/unsplash/select_base_photos.py
"""

import html
import sys
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
WORK_DIR = REPO_ROOT / "data" / "unsplash_work"
SCORES_CSV = WORK_DIR / "element_scores.csv"
OUT_CSV = WORK_DIR / "base_photos.csv"
OUT_HTML = WORK_DIR / "base_photos.html"

CATEGORIES = ["people", "landscape", "still_life"]
PER_CATEGORY = 4
ALTERNATES = 3

# Elements the planned flaws should lower (blur, noise, exposure, color, crop).
TARGET_ELEMENTS = [
    "sharpness", "contrast_brightness", "quality_of_light", "color", "composition", "subject",
]

EXCLUDE_IDS: list[str] = ["_3LvzSuueSM", "hI7OWBDxOEs", "x-oAsnquBg8", "JhzuzaHnfpo", "e6gNFrIL9Qg", "hmtD7tLRnws", "BYRFooJ_0ZY", "C5mrwhFTEvY", "jh8WipwZKBY", "SmJ3mA0BxG4", "b-QdWBnOztc", "3FDNIEAT6Qk"]
INCLUDE_IDS: list[str] = ["ATVZGXO457I", "b-QdWBnOztc", "Z60mHawE0U0", "Ywr4ytWQuuY", "s8L7-feygjw", "Irk9KPCWZoY", "H-i1oc7eMhg", "jxslQxviEJ0"]


def rank_photos(scores: pd.DataFrame) -> pd.DataFrame:
    ranked = scores.copy()
    ranked["targets_at_4_plus"] = (ranked[TARGET_ELEMENTS] >= 4).sum(axis=1)
    ranked["target_total"] = ranked[TARGET_ELEMENTS].sum(axis=1)
    ranked["forced"] = ranked["photo_id"].isin(INCLUDE_IDS)
    ranked = ranked[~ranked["photo_id"].isin(EXCLUDE_IDS)]
    # Forced picks first, then photos with the most room to drop.
    return ranked.sort_values(
        ["forced", "targets_at_4_plus", "target_total"], ascending=False
    )


def choose(ranked: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for category in CATEGORIES:
        pool = ranked[ranked["category"] == category]
        if len(pool) < PER_CATEGORY:
            print(f"Warning: only {len(pool)} '{category}' photos available (wanted {PER_CATEGORY}).")
        chosen = pool.head(PER_CATEGORY).assign(role="chosen")
        alternates = pool.iloc[PER_CATEGORY : PER_CATEGORY + ALTERNATES].assign(role="alternate")
        rows.extend([chosen, alternates])
    return pd.concat(rows)


def photo_card(row: pd.Series) -> str:
    score_cells = "".join(
        f'<span class="{"low" if row[e] < 4 else ""}">{e.replace("_", " ")}: {row[e]}</span>'
        for e in TARGET_ELEMENTS
    )
    return f"""
    <figure class="{row['role']}">
      <img src="images/{html.escape(row['photo_id'])}.jpg" alt="{html.escape(str(row['ai_description']))}">
      <figcaption>
        <strong>{row['role'].upper()}</strong> &middot; <code>{html.escape(row['photo_id'])}</code><br>
        {html.escape(str(row['ai_description']))}<br>
        <span class="scores">{score_cells}</span><br>
        <a href="{html.escape(row['photo_url'])}" target="_blank">Unsplash page</a>
      </figcaption>
    </figure>"""


def write_html(selection: pd.DataFrame) -> None:
    sections = []
    for category in CATEGORIES:
        cards = "".join(photo_card(r) for _, r in selection[selection["category"] == category].iterrows())
        sections.append(f"<h2>{category.replace('_', ' ').title()}</h2><div class='grid'>{cards}</div>")

    page = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>Base photos for flawed-copy experiment</title>
<style>
  :root {{ --bg: #ffffff; --fg: #1a1a1a; --muted: #666; --card: #f4f4f4; --low: #b00020; --chosen: #2e7d32; }}
  @media (prefers-color-scheme: dark) {{
    :root {{ --bg: #161616; --fg: #eeeeee; --muted: #aaa; --card: #242424; --low: #ff6b81; --chosen: #66bb6a; }}
  }}
  body {{ font-family: system-ui, sans-serif; background: var(--bg); color: var(--fg); margin: 2rem; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 1rem; }}
  figure {{ margin: 0; background: var(--card); padding: .75rem; border-radius: 8px; border: 3px solid transparent; }}
  figure.chosen {{ border-color: var(--chosen); }}
  figure.alternate {{ opacity: .75; }}
  img {{ width: 100%; height: 220px; object-fit: cover; border-radius: 4px; }}
  figcaption {{ font-size: .85rem; line-height: 1.5; margin-top: .5rem; }}
  .scores span {{ display: inline-block; margin-right: .5rem; color: var(--muted); }}
  .scores span.low {{ color: var(--low); font-weight: 600; }}
  a {{ color: inherit; }}
</style></head><body>
<h1>Base photos for flawed-copy experiment</h1>
<p>Green border = chosen. Faded = alternate. Scores in red are below 4 (little room to drop).</p>
{''.join(sections)}
</body></html>"""
    OUT_HTML.write_text(page, encoding="utf-8")


def main() -> None:
    if not SCORES_CSV.exists():
        sys.exit("Run scripts/unsplash/score_elements.py first.")
    scores = pd.read_csv(SCORES_CSV)

    selection = choose(rank_photos(scores))
    chosen = selection[selection["role"] == "chosen"]
    chosen.drop(columns=["role", "forced"]).to_csv(OUT_CSV, index=False)
    write_html(selection)

    print(f"Chosen: {len(chosen)} photos")
    print(chosen.groupby("category").size().to_string())
    print("\nPhotos with a target element below 4:")
    weak = chosen[chosen["targets_at_4_plus"] < len(TARGET_ELEMENTS)]
    if weak.empty:
        print("  none")
    for _, r in weak.iterrows():
        low = [e for e in TARGET_ELEMENTS if r[e] < 4]
        print(f"  {r['photo_id']} ({r['category']}): {', '.join(low)}")
    print(f"\nWrote {OUT_CSV}")
    print(f"Open the gallery: start {OUT_HTML.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()