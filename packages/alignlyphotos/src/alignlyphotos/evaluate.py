"""Compare alignlyphotos's levels with what people said about the same photos.

Labels come from a CSV with a `photo` column (path relative to the CSV) and one column per
rule, named exactly as the rule, holding meets, mixed, misses, cannot_assess or
not_applicable. Blank cells are skipped, so each person can label only what they looked at.
Any other column (notes, labeller) is ignored.
"""

from __future__ import annotations

import csv
from pathlib import Path

from alignlyphotos import scorer
from alignlyphotos.card import Card

ALIASES = {"na": "not_applicable", "n/a": "not_applicable", "cant_assess": "cannot_assess"}


def read_labels(path, card: Card) -> tuple[list[dict], list[str]]:
    """Read a labels CSV. Returns (labels, warnings). Each label is
    {"photo": absolute path, "levels": {rule name: level}}."""
    path = Path(path)
    names = [rule.name for rule in card.rules]
    warnings, labels = [], []
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or "photo" not in reader.fieldnames:
            raise ValueError("labels CSV needs a 'photo' column")
        unknown = [c for c in reader.fieldnames if c not in names and c != "photo"]
        if unknown:
            warnings.append(f"ignored columns (not rule names): {', '.join(unknown)}")
        for line, row in enumerate(reader, 2):
            photo = (row.get("photo") or "").strip()
            if not photo:
                continue
            levels = {}
            for name in names:
                value = (row.get(name) or "").strip().lower().replace(" ", "_")
                value = ALIASES.get(value, value)
                if not value:
                    continue
                if value in scorer.ANSWERS:
                    levels[name] = value
                else:
                    warnings.append(f"line {line}: {name} '{value}' is not a level, skipped")
            labels.append({"photo": str((path.parent / photo).resolve()), "levels": levels})
    return labels, warnings


def evaluate(labels: list[dict], checked: list[dict], card: Card) -> dict:
    """Compare labels with checked rows (from batch.check_many). Photos are matched by full
    path, then by file name when that is unique."""
    by_path = {str(Path(r["photo"]).resolve()): r for r in checked}
    by_name: dict[str, list] = {}
    for r in checked:
        by_name.setdefault(Path(r["photo"]).name, []).append(r)

    pairs, missing, failed = [], [], []
    for label in labels:
        row = by_path.get(label["photo"])
        if row is None:
            same_name = by_name.get(Path(label["photo"]).name, [])
            row = same_name[0] if len(same_name) == 1 else None
        if row is None:
            missing.append(label["photo"])
        elif not row["ok"]:
            failed.append(label["photo"])
        else:
            pairs.append((label, {r.name: r for r in row["result"].rules}))

    compared = [
        (label["photo"], name, level, answers[name])
        for label, answers in pairs
        for name, level in label["levels"].items()
        if name in answers
    ]
    per_rule = []
    for rule in card.rules:
        mine = [(human, a.level) for _, name, human, a in compared if name == rule.name]
        if mine:
            per_rule.append(
                {
                    "rule": rule.name,
                    "n": len(mine),
                    "agree": sum(h == m for h, m in mine) / len(mine),
                    "misses_labelled": sum(h == "misses" for h, _ in mine),
                    "misses_caught": sum(h == m == "misses" for h, m in mine),
                    "misses_wrongly": sum(m == "misses" != h for h, m in mine),
                }
            )
    per_rule.sort(key=lambda r: r["agree"])
    confusion: dict[str, dict[str, int]] = {}
    for _, _, human, a in compared:
        cell = confusion.setdefault(human, {})
        cell[a.level] = cell.get(a.level, 0) + 1
    return {
        "labelled": len(labels),
        "compared_photos": len(pairs),
        "compared_answers": len(compared),
        "missing": missing,
        "failed": failed,
        "agree": sum(h == a.level for _, _, h, a in compared) / len(compared) if compared else None,
        "confusion": confusion,  # label level -> model level -> count
        "rules": per_rule,
        "disagreements": [
            {
                "photo": photo,
                "rule": name,
                "label": human,
                "model": a.level,
                "justification": a.justification,
            }
            for photo, name, human, a in compared
            if human != a.level
        ],
    }


def format_report(report: dict, limit: int = 15) -> str:
    def pct(x):
        return "n/a" if x is None else f"{x:.0%}"

    lines = [
        f"Compared {report['compared_answers']} rule answers on {report['compared_photos']} "
        f"of {report['labelled']} labelled photos."
    ]
    if report["missing"]:
        lines.append(f"Not checked (no result found): {len(report['missing'])}")
    if report["failed"]:
        lines.append(f"Checking failed: {len(report['failed'])}")
    if not report["compared_answers"]:
        lines.append("Nothing to compare: no labelled rule matches a checked photo.")
        return "\n".join(lines)
    lines.append(f"Same level as the label: {pct(report['agree'])}")

    levels = [level for level in scorer.ANSWERS if level in report["confusion"]]
    seen = scorer.ANSWERS
    lines += ["", "Label (rows) against alignlyphotos (columns):"]
    lines.append("  " + " " * 15 + "".join(f"{level[:13]:>15}" for level in seen))
    for level in levels:
        row = report["confusion"][level]
        lines.append(f"  {level:<15}" + "".join(f"{row.get(m, 0):>15}" for m in seen))

    width = max(len(r["rule"]) for r in report["rules"])
    lines += [
        "",
        "Per rule (worst first):",
        f"  {'Rule':<{width}}  {'n':>3}  {'Agree':>5}  {'Misses caught':>13}  {'Wrong misses':>12}",
    ]
    for r in report["rules"]:
        caught = f"{r['misses_caught']}/{r['misses_labelled']}"
        lines.append(
            f"  {r['rule']:<{width}}  {r['n']:>3}  {pct(r['agree']):>5}  {caught:>13}  "
            f"{r['misses_wrongly']:>12}"
        )

    if report["disagreements"]:
        lines += ["", "Disagreements:"]
        for d in report["disagreements"][:limit]:
            lines.append(
                f"  {Path(d['photo']).name}  {d['rule']}: label {d['label']}, "
                f"alignlyphotos {d['model']}"
            )
            if d["justification"]:
                lines.append(f"      alignlyphotos said: {d['justification']}")
        if len(report["disagreements"]) > limit:
            lines.append(f"  ... and {len(report['disagreements']) - limit} more (use --json)")
    return "\n".join(lines)
