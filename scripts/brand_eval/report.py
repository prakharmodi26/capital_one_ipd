# /// script
# requires-python = ">=3.12"
# dependencies = ["pandas>=2.2"]
# ///
"""Confusion matrices for each photo group, method and rule variant (no Qwen calls).

Reads the stored pipeline results and applies the fixed verdict rules in
several ways:
  code only               the default non-LLM stage: measurements and limits only
  full pipeline           universal checks, Qwen, cross-checks, verdict rules
  qwen + rules only       Qwen's judgments with the verdict rules, before the
                          cross-checks and universal checks
  full, no perspective    full pipeline with the perspective element dropped
  full, stricter levels   color, composition and environment set to "must"
  full, AI suspicion rejects   no_ai_imagery set to "must"

Photo groups:
  Capital One 32 (fit)          Capital One's Do and Don't photos; the default
                                limits were fitted on them, so an upper bound
  unseen on-brand photos        Capital One's gallery and photo-type grids
  edited Capital One Do photos  Do photos with one rule broken on purpose (fit bases)
  edited unseen photos          unseen photos with one rule broken on purpose

Outputs (in data/brand_eval/, which Git ignores):
  photo_results.csv   one row per group, method, photo and repeat
  matrices.csv        one row per group and method: matrix counts and summary rates
  edits.csv           catch rates per edit, method and base
  report.html         the tables, with file names and captions only (no images)

Run from the repo root:
  uv run scripts/brand_eval/report.py
"""

import html
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import guideline as guideline_md  # noqa: E402
import policy  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).parent
LABELS_CSV = HERE / "capone_labels.csv"
GUIDELINE_MD = HERE / "guidelines" / "capital_one.md"
WORK_DIR = REPO_ROOT / "data" / "brand_eval"
MANIFEST_CSV = WORK_DIR / "unseen" / "manifest.csv"
RESULTS_JSONL = WORK_DIR / "pipeline_results.jsonl"
PHOTO_CSV = WORK_DIR / "photo_results.csv"
MATRICES_CSV = WORK_DIR / "matrices.csv"
EDITS_CSV = WORK_DIR / "edits.csv"
REPORT_HTML = WORK_DIR / "report.html"

PROMPT_VERSION = "v2"
VERDICTS = [policy.ALIGNED, policy.REVIEW, policy.NOT_ALIGNED]
STRICTER = {"color": "must", "composition": "must", "environment": "must"}
ALL_METHODS = ["code only", "qwen + rules only", "full pipeline", "full, no perspective",
               "full, stricter levels", "full, AI suspicion rejects"]
MAIN_GROUP = "Capital One 32 (fit)"
GROUP_ORDER = [MAIN_GROUP, "unseen on-brand photos", "edited Capital One Do photos", "edited unseen photos"]


def load_labels() -> pd.DataFrame:
    """Truth for every photo: Capital One's labels plus the unseen manifest."""
    capone = pd.read_csv(LABELS_CSV, dtype=str).fillna("")
    capone = capone[capone["in_scope"] == "yes"]
    rows = [{"stem": Path(r.file).stem, "truth": r.truth, "expected_elements": r.expected_elements,
             "caption": r.caption, "edit": "", "base": Path(r.file).stem, "base_source": "capone"}
            for r in capone.itertuples()]
    if MANIFEST_CSV.exists():
        manifest = pd.read_csv(MANIFEST_CSV, dtype=str).fillna("")
        rows += [{"stem": r.stem, "truth": r.truth, "expected_elements": r.expected_elements,
                  "caption": f"{r.base_source}, {r.edit}", "edit": r.edit, "base": r.base,
                  "base_source": r.base_source}
                 for r in manifest.itertuples()]
    return pd.DataFrame(rows).set_index("stem")


def group_of(record: dict, label: pd.Series) -> str:
    if record["set"] == "main":
        return MAIN_GROUP
    if label["edit"] in ("", "none"):
        return "unseen on-brand photos"
    return "edited Capital One Do photos" if label["base_source"] == "capone_do" else "edited unseen photos"


def load_records(guideline: guideline_md.Guideline) -> list[dict]:
    with RESULTS_JSONL.open(encoding="utf-8") as f:
        records = [json.loads(line) for line in f if line.strip()]
    latest = {}
    for r in records:
        if r.get("prompt_sha") == guideline.prompt_sha and r["prompt_version"] == PROMPT_VERSION and r["set"] != "smudge":
            latest[(r["set"], r["stem"], r["repeat"])] = r
    return list(latest.values())


def judge(guideline, record: dict, method: str) -> tuple[str, dict, list[str]]:
    """Returns the verdict, the final element statuses, and the reasons."""
    numbers = record["measurements"]
    qwen = {e["id"]: e["status"] for e in record["elements"]}
    universal = policy.universal_checks(record["basics"], record["ai_metadata"])

    if method == "code only":
        statuses = policy.code_only_statuses(guideline, numbers)
        checked = {k: v for k, v in statuses.items() if v != "unchecked"}
        verdict, reasons = policy.verdict(guideline, checked, universal)
        return verdict, statuses, reasons
    if method == "qwen + rules only":
        verdict, reasons = policy.verdict(guideline, qwen)
        return verdict, qwen, reasons

    statuses, conflicts = policy.cross_check(guideline, qwen, numbers)
    overrides = {}
    if method == "full, no perspective":
        statuses = {k: v for k, v in statuses.items() if k != "perspective"}
        conflicts = [c for c in conflicts if not c.startswith("perspective")]
    elif method == "full, stricter levels":
        overrides = STRICTER
    elif method == "full, AI suspicion rejects":
        overrides = {"no_ai_imagery": "must"}
    verdict, reasons = policy.verdict(guideline, statuses, universal, record["watermark_present"], conflicts, overrides)
    return verdict, statuses, reasons


def photo_rows(guideline, records: list[dict], labels: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for record in records:
        label = labels.loc[record["stem"]]
        group = group_of(record, label)
        expected = set(filter(None, label["expected_elements"].split(";")))
        methods = ALL_METHODS if group == MAIN_GROUP else ALL_METHODS[:3]
        for method in methods:
            if method == "code only" and record["repeat"] != 1:
                continue  # code is deterministic; one row per photo
            verdict, statuses, reasons = judge(guideline, record, method)
            failed = {k for k, v in statuses.items() if v == "fail"}
            rows.append({
                "group": group, "method": method, "set": record["set"], "stem": record["stem"],
                "repeat": record["repeat"], "truth": "Do" if label["truth"] == "compliant" else "Don't",
                "edit": label["edit"], "base": label["base"], "verdict": verdict,
                "right_reason": bool(expected & failed) if expected else None,
                "natural_editing": statuses.get("natural_editing", ""), "brand_fit": statuses.get("brand_fit", ""),
                "failed": ", ".join(sorted(failed)),
                "unclear": ", ".join(sorted(k for k, v in statuses.items() if v == "unclear")),
                "reasons": "; ".join(reasons), "caption": label["caption"],
            })
    return pd.DataFrame(rows)


def _rate(mask: pd.Series) -> str:
    return f"{int(mask.sum())}/{len(mask)} ({mask.mean():.0%})" if len(mask) else ""


def summarize(rows: pd.DataFrame) -> pd.DataFrame:
    out = []
    for (group, method), sub in rows.groupby(["group", "method"], sort=False):
        entry = {"group": group, "method": method, "photos": sub["stem"].nunique(), "results": len(sub)}
        for truth in ("Do", "Don't"):
            for verdict in VERDICTS:
                entry[f"{truth} -> {verdict}"] = int(((sub["truth"] == truth) & (sub["verdict"] == verdict)).sum())
        dos, donts = sub[sub["truth"] == "Do"], sub[sub["truth"] == "Don't"]
        entry["false approvals (Don't aligned)"] = _rate(donts["verdict"] == policy.ALIGNED)
        entry["false rejections (Do not aligned)"] = _rate(dos["verdict"] == policy.NOT_ALIGNED)
        entry["Do aligned"] = _rate(dos["verdict"] == policy.ALIGNED)
        entry["Don't caught (review or not aligned)"] = _rate(donts["verdict"] != policy.ALIGNED)
        entry["Don't not aligned"] = _rate(donts["verdict"] == policy.NOT_ALIGNED)
        entry["Don't failed for the right reason"] = _rate(donts["right_reason"].astype(bool)) if len(donts) else ""
        agreement = sub.groupby("stem")["verdict"].agg(lambda v: v.value_counts().iloc[0] / len(v))
        entry["photos with unstable verdict"] = int((agreement < 1).sum())
        out.append(entry)
    table = pd.DataFrame(out)
    table["order"] = table["group"].map(GROUP_ORDER.index)
    return table.sort_values("order", kind="stable").drop(columns="order")


def edit_table(rows: pd.DataFrame) -> pd.DataFrame:
    """Per edit, method and base kind: share caught, share rejected, share failed for
    the right reason, and share caught among copies whose unedited base was aligned
    (a method that already flags the base would "catch" its copies for free)."""
    edits = rows[rows["group"].str.startswith("edited")].copy()
    if edits.empty:
        return pd.DataFrame()
    originals = rows[rows["edit"].isin(["", "none"]) & (rows["repeat"] == 1)]
    base_verdict = originals.set_index(["method", "stem"])["verdict"].to_dict()
    edits["base_aligned"] = [base_verdict.get((m, b)) == policy.ALIGNED for m, b in zip(edits["method"], edits["base"])]
    table = edits.groupby(["edit", "method", "group"]).agg(
        photos=("stem", "nunique"),
        caught=("verdict", lambda v: (v != policy.ALIGNED).mean()),
        rejected=("verdict", lambda v: (v == policy.NOT_ALIGNED).mean()),
        right_reason=("right_reason", lambda v: v.astype(bool).mean()),
        clean_bases=("base_aligned", "sum"),
    ).reset_index()
    caught_clean = edits[edits["base_aligned"]].groupby(["edit", "method", "group"])["verdict"].agg(
        lambda v: (v != policy.ALIGNED).mean()).rename("caught_when_base_aligned")
    table = table.merge(caught_clean, on=["edit", "method", "group"], how="left")
    return table.round(2)


def element_table(guideline, records: list[dict], labels: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for record in (r for r in records if r["set"] == "main"):
        statuses, _ = policy.cross_check(guideline, {e["id"]: e["status"] for e in record["elements"]}, record["measurements"])
        side = "Do" if labels.loc[record["stem"], "truth"] == "compliant" else "Don't"
        rows += [{"element": k, "side": side, "status": v} for k, v in statuses.items()]
    table = pd.DataFrame(rows).groupby(["element", "side", "status"]).size().unstack(["side", "status"], fill_value=0)
    columns = pd.MultiIndex.from_product([["Do", "Don't"], ["pass", "unclear", "fail"]], names=["side", "status"])
    return table.reindex(index=[e.id for e in guideline.elements], columns=columns, fill_value=0)


def write_html(guideline, summary, rows, elements, edits) -> None:
    def matrix(sub: pd.DataFrame) -> str:
        head = "".join(f"<th>{v}</th>" for v in VERDICTS)
        body = ""
        for truth in ("Do", "Don't"):
            part = sub[sub["truth"] == truth]
            if part.empty:
                continue
            cells = "".join(f"<td>{int((part['verdict'] == v).sum())}</td>" for v in VERDICTS)
            body += f"<tr><th>{truth}</th>{cells}</tr>"
        return f"<table class='matrix'><tr><th>truth \\ verdict</th>{head}</tr>{body}</table>"

    stat_keys = ["false approvals (Don't aligned)", "false rejections (Do not aligned)", "Do aligned",
                 "Don't caught (review or not aligned)", "Don't not aligned", "Don't failed for the right reason",
                 "photos with unstable verdict"]
    sections = []
    for group in GROUP_ORDER:
        group_rows = summary[summary["group"] == group]
        if group_rows.empty:
            continue
        sections.append(f"<h2>{html.escape(group)}</h2>")
        for _, s in group_rows.iterrows():
            sub = rows[(rows["group"] == group) & (rows["method"] == s["method"])]
            stats = "".join(f"<li>{html.escape(k)}: <b>{html.escape(str(s[k]))}</b></li>" for k in stat_keys if s[k] != "")
            sections.append(f"<section><h3>{html.escape(s['method'])}</h3><p>{s['photos']} photos, {s['results']} results</p>"
                            f"<div class='row'>{matrix(sub)}<ul>{stats}</ul></div></section>")

    detail = rows[(rows["group"] == MAIN_GROUP) & (rows["method"] == "full pipeline")].groupby(["stem", "truth", "caption"]).agg(
        verdicts=("verdict", lambda v: ", ".join(v)), failed=("failed", lambda v: " | ".join(sorted(set(v))))).reset_index()
    REPORT_HTML.write_text(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Brand check results</title>
<style>
:root {{ --bg:#fff; --fg:#1d1d1f; --muted:#666; --line:#ddd; --head:#f4f4f6; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#141416; --fg:#eee; --muted:#aaa; --line:#333; --head:#1f1f23; }} }}
body {{ background:var(--bg); color:var(--fg); font:15px/1.5 system-ui, sans-serif; margin:0 auto; max-width:1100px; padding:16px; }}
table {{ border-collapse:collapse; margin:8px 0; }} th, td {{ border:1px solid var(--line); padding:4px 8px; text-align:left; }}
th {{ background:var(--head); }} .matrix td {{ text-align:center; min-width:70px; }}
.row {{ display:flex; flex-wrap:wrap; gap:24px; align-items:flex-start; }} .note {{ color:var(--muted); }}
.detail {{ font-size:13px; }} section {{ border-top:1px solid var(--line); margin-top:12px; }}
div.scroll {{ overflow-x:auto; }}
</style></head><body>
<h1>Brand check results: {html.escape(guideline.brand)} guideline v{html.escape(guideline.version)}</h1>
<p class="note">The Capital One 32 are fit accuracy (the default limits came from them), an upper bound.
The unseen photos were never used to fit anything; the edited copies break one rule on purpose, so their
truth is known, but the edits are synthetic. Code only is counted once per photo.</p>
{''.join(sections)}
<h2>Catch rate per edit</h2><div class="scroll">{edits.to_html(index=False, classes="detail") if not edits.empty else ""}</div>
<h2>Capital One 32, full pipeline, per photo</h2><div class="scroll">{detail.to_html(index=False, escape=True, classes="detail")}</div>
<h2>Capital One 32, element statuses after cross-checks</h2><div class="scroll">{elements.to_html(escape=True, classes="detail")}</div>
</body></html>""", encoding="utf-8")


def main() -> None:
    guideline = guideline_md.load(GUIDELINE_MD)
    labels = load_labels()
    records = [r for r in load_records(guideline) if r["stem"] in labels.index]
    if not records:
        sys.exit(f"No results for guideline prompt text {guideline.prompt_sha} and prompt {PROMPT_VERSION}. Run run_eval.py first.")

    rows = photo_rows(guideline, records, labels)
    summary = summarize(rows)
    edits = edit_table(rows)
    elements = element_table(guideline, records, labels)
    rows.to_csv(PHOTO_CSV, index=False)
    summary.to_csv(MATRICES_CSV, index=False)
    edits.to_csv(EDITS_CSV, index=False)
    write_html(guideline, summary, rows, elements, edits)

    print(f"Guideline {guideline.brand} v{guideline.version} (prompt {guideline.prompt_sha})\n")
    for group in GROUP_ORDER:
        for _, s in summary[summary["group"] == group].iterrows():
            print(f"== {group} | {s['method']}  ({s['photos']} photos, {s['results']} results)")
            for truth in ("Do", "Don't"):
                counts = [s[f"{truth} -> {v}"] for v in VERDICTS]
                if sum(counts):
                    print(f"   {truth:6} aligned {counts[0]:>4}   review {counts[1]:>4}   not aligned {counts[2]:>4}")
            approvals, right = s["false approvals (Don't aligned)"], s["Don't failed for the right reason"]
            print(f"   false approvals {approvals or '-'}, false rejections {s['false rejections (Do not aligned)'] or '-'}, "
                  f"right reason {right or '-'}\n")
    if not edits.empty:
        print("Catch rate per edit (caught = review or not aligned):")
        print(edits.pivot_table(index="edit", columns=["group", "method"], values="caught").round(2).to_string())
        print("\nFailed for the right reason, per edit:")
        print(edits.pivot_table(index="edit", columns=["group", "method"], values="right_reason").round(2).to_string())
    print("\nElement statuses, Capital One 32 (full pipeline, after cross-checks):")
    print(elements.to_string())
    print(f"\nWrote {MATRICES_CSV}, {PHOTO_CSV}, {EDITS_CSV} and {REPORT_HTML}")


if __name__ == "__main__":
    main()
