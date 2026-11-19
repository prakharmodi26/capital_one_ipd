"""Compare brandcheck's scores with what people said about the same photos.

Labels come from a CSV with a `photo` column (path relative to the CSV), an optional
`on_brand` column (yes/no) and optional columns named after criterion ids (100, 75, 50, 25, 0,
or na for not applicable). Blank cells are skipped, so each person can label only what they
looked at. Any other column (notes, labeller) is ignored.
"""

from __future__ import annotations

import csv
from pathlib import Path

from brandcheck import cards

DEFAULT_THRESHOLD = 70
NA = {"na", "n/a", "not_applicable", "cannot_assess", "none"}
YES = {"yes", "y", "true", "1", "on"}
NO = {"no", "n", "false", "0", "off"}
SKIP = {"photo", "on_brand"}


def read_labels(path, card: dict) -> tuple[list[dict], list[str]]:
    """Read a labels CSV. Returns (labels, warnings). Each label is
    {"photo": absolute path, "on_brand": True/False/None, "scores": {id: int or None}}."""
    path = Path(path)
    ids = {f["id"] for f in card["fields"]}
    warnings = []
    labels = []
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or "photo" not in reader.fieldnames:
            raise ValueError("labels CSV needs a 'photo' column")
        unknown = [c for c in reader.fieldnames if c not in ids and c not in SKIP]
        if unknown:
            warnings.append(f"ignored columns (not criterion ids): {', '.join(unknown)}")
        for line, row in enumerate(reader, 2):
            photo = (row.get("photo") or "").strip()
            if not photo:
                continue
            label = {
                "photo": str((path.parent / photo).resolve()),
                "on_brand": None,
                "scores": {},
            }
            on_brand = (row.get("on_brand") or "").strip().lower()
            if on_brand in YES:
                label["on_brand"] = True
            elif on_brand in NO:
                label["on_brand"] = False
            elif on_brand:
                warnings.append(f"line {line}: on_brand '{on_brand}' is not yes/no, skipped")
            for criterion in ids:
                value = (row.get(criterion) or "").strip().lower()
                if not value:
                    continue
                if value in NA:
                    label["scores"][criterion] = None
                elif value in cards.SCORES:
                    label["scores"][criterion] = int(value)
                else:
                    warnings.append(f"line {line}: {criterion} '{value}' is not 100/75/50/25/0/na")
            labels.append(label)
    return labels, warnings


def evaluate(labels: list[dict], scored: list[dict], card: dict, *, threshold=DEFAULT_THRESHOLD):
    """Compare labels with scored rows (from batch.check_many or saved --json output).
    Photos are matched by full path, then by file name."""
    by_path = {str(Path(r["photo"]).resolve()): r for r in scored}
    by_name = {}
    for r in scored:
        by_name.setdefault(Path(r["photo"]).name, []).append(r)

    pairs, missing, failed = [], [], []
    for label in labels:
        row = by_path.get(label["photo"])
        if row is None:
            same_name = by_name.get(Path(label["photo"]).name, [])
            row = same_name[0] if len(same_name) == 1 else None
        if row is None:
            missing.append(label["photo"])
        elif not row.get("ok", True):
            failed.append(label["photo"])
        else:
            pairs.append((label, row.get("result", row)))

    names = {f["id"]: f["name"] for f in card["fields"]}
    return {
        "threshold": threshold,
        "labelled": len(labels),
        "compared": len(pairs),
        "missing": missing,
        "failed": failed,
        "on_brand": _on_brand(pairs, threshold),
        "criteria": _criteria(pairs, names),
        "disagreements": _disagreements(pairs, names),
    }


def _brand_score(result):
    bs = result.get("brand_score")
    return bs["score"] if bs else None


def _on_brand(pairs, threshold):
    items = [
        (label["on_brand"], _brand_score(result), label["photo"])
        for label, result in pairs
        if label["on_brand"] is not None and _brand_score(result) is not None
    ]
    if not items:
        return None

    def counts(t):
        tp = sum(1 for truth, s, _ in items if not truth and s < t)  # off-brand, flagged
        fn = sum(1 for truth, s, _ in items if not truth and s >= t)  # off-brand, missed
        fp = sum(1 for truth, s, _ in items if truth and s < t)  # on-brand, flagged
        tn = sum(1 for truth, s, _ in items if truth and s >= t)
        return tp, fn, fp, tn

    tp, fn, fp, tn = counts(threshold)
    best = max(range(0, 101, 5), key=lambda t: (sum(counts(t)[::3]), -abs(t - threshold)))
    btp, _, _, btn = counts(best)
    return {
        "photos": len(items),
        "accuracy": (tp + tn) / len(items),
        "off_brand_caught": tp / (tp + fn) if tp + fn else None,
        "flags_correct": tp / (tp + fp) if tp + fp else None,
        "counts": {"off_caught": tp, "off_missed": fn, "on_flagged": fp, "on_passed": tn},
        "best_threshold": best,
        "best_accuracy": (btp + btn) / len(items),
        "wrong": [
            {"photo": p, "label": "on-brand" if truth else "off-brand", "score": s}
            for truth, s, p in items
            if truth != (s >= threshold)
        ],
    }


def _criteria(pairs, names):
    stats = {}
    for label, result in pairs:
        answers = {a["id"]: a["score"] for a in result["answers"]}
        for criterion, human in label["scores"].items():
            if criterion not in answers:
                continue
            model = answers[criterion]
            s = stats.setdefault(criterion, {"n": 0, "exact": 0, "close": 0, "diffs": []})
            s["n"] += 1
            if human is None or model is None:
                same = human is None and model is None
                s["exact"] += same
                s["close"] += same
            else:
                diff = abs(human - model)
                s["exact"] += diff == 0
                s["close"] += diff <= 25
                s["diffs"].append(diff)
    rows = []
    for criterion, s in stats.items():
        rows.append(
            {
                "id": criterion,
                "name": names.get(criterion, criterion),
                "n": s["n"],
                "exact": s["exact"] / s["n"],
                "within_one_step": s["close"] / s["n"],
                "mean_diff": sum(s["diffs"]) / len(s["diffs"]) if s["diffs"] else None,
            }
        )
    rows.sort(key=lambda r: r["exact"])
    return rows


def _disagreements(pairs, names, limit=10):
    found = []
    for label, result in pairs:
        answers = {a["id"]: a for a in result["answers"]}
        for criterion, human in label["scores"].items():
            a = answers.get(criterion)
            if not a:
                continue
            model = a["score"]
            if human == model:
                continue
            gap = abs(human - model) if human is not None and model is not None else 50
            found.append(
                {
                    "photo": label["photo"],
                    "rule": names.get(criterion, criterion),
                    "label": "n/a" if human is None else human,
                    "model": a["answer"] if model is None else model,
                    "gap": gap,
                    "evidence": a["evidence"],
                }
            )
    found.sort(key=lambda d: -d["gap"])
    return found[:limit]


def format_report(report: dict) -> str:
    def pct(x):
        return "n/a" if x is None else f"{x:.0%}"

    lines = [f"Compared {report['compared']} of {report['labelled']} labelled photos."]
    if report["missing"]:
        lines.append(f"Not scored (no result found): {len(report['missing'])}")
    if report["failed"]:
        lines.append(f"Scoring failed: {len(report['failed'])}")

    ob = report["on_brand"]
    if ob:
        c = ob["counts"]
        lines += [
            "",
            f"On-brand vs off-brand (photos under {report['threshold']}% are flagged):",
            f"  Agreement with labels: {pct(ob['accuracy'])} of {ob['photos']} photos",
            f"  Off-brand photos caught: {pct(ob['off_brand_caught'])} "
            f"({c['off_caught']} caught, {c['off_missed']} missed)",
            f"  Flags that were right: {pct(ob['flags_correct'])} "
            f"({c['on_flagged']} on-brand photos flagged by mistake)",
            f"  Best cut-off on this data: {ob['best_threshold']}% "
            f"({pct(ob['best_accuracy'])} agreement)",
        ]

    if report["criteria"]:
        width = max(len(r["name"]) for r in report["criteria"])
        lines += [
            "",
            "Per rule (worst first):",
            f"  {'Rule':<{width}}  {'n':>3}  {'Exact':>5}  {'±1 step':>7}  {'Avg gap':>7}",
        ]
        for r in report["criteria"]:
            gap = "" if r["mean_diff"] is None else f"{r['mean_diff']:.0f}"
            lines.append(
                f"  {r['name']:<{width}}  {r['n']:>3}  {pct(r['exact']):>5}  "
                f"{pct(r['within_one_step']):>7}  {gap:>7}"
            )

    if report["disagreements"]:
        lines += ["", "Biggest disagreements:"]
        for d in report["disagreements"]:
            lines.append(
                f"  {Path(d['photo']).name}  {d['rule']}: label {d['label']}, model {d['model']}"
            )
            lines.append(f"      model said: {d['evidence']}")
    if not ob and not report["criteria"]:
        lines.append("Nothing to compare: the labels have no on_brand or criterion scores.")
    return "\n".join(lines)
