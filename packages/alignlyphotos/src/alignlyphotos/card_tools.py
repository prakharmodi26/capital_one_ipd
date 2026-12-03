"""Look at a card and change it: show it as a table, change rules, save it as Markdown.

    card = load_card("guideline.md")
    print(card_table(card))
    card = edit_card(card, add_misses={"Bright, natural light": "The photo is mostly dark."})
    save_card(card, "guideline.md")

A rule is picked by its name (any case) or its number in `card_table`, starting at 1.
"""

from __future__ import annotations

from pathlib import Path

from alignlyphotos import scorer
from alignlyphotos.card import Card, InvalidCard, Rule


def card_to_markdown(card: Card) -> str:
    """The card as a Markdown guideline that `load_card` and the Alignly app both read."""
    out = [f"# {card.name}", ""]
    for rule in card.rules:
        out.append(f"## {rule.name}")
        out.append(f"Applies to: {rule.applies_to or scorer.EVERY_PHOTO}")
        for kind, label in scorer.LINE_KINDS.items():
            out += [f"- {label}: {text}" for text in getattr(rule, kind)]
        out.append("")
    return "\n".join(out)


def save_card(card: Card, path) -> Path:
    """Write the card as a Markdown guideline. Returns the path."""
    path = Path(path)
    path.write_text(card_to_markdown(card), encoding="utf-8")
    return path


def find_rule(card: Card, which) -> int:
    """The index of a rule picked by name (any case) or number (from 1)."""
    text = str(which).strip()
    if text.isdigit() and 1 <= int(text) <= len(card.rules):
        return int(text) - 1
    for i, rule in enumerate(card.rules):
        if rule.name.casefold() == text.casefold():
            return i
    raise InvalidCard(
        [f"no rule '{text}' (use a rule name or a number from 1 to {len(card.rules)})"]
    )


def card_table(card: Card) -> str:
    """Every rule on one line: number, name, what it applies to and how many lines it has."""
    rows = [("#", "Rule", "Applies to", "Meets", "Misses", "Mixed", "Not a fault")]
    for i, rule in enumerate(card.rules, 1):
        applies = rule.applies_to or scorer.EVERY_PHOTO
        rows.append(
            (
                str(i),
                rule.name,
                applies if len(applies) <= 40 else applies[:37] + "...",
                *(str(len(getattr(rule, kind))) for kind in scorer.LINE_KINDS),
            )
        )
    widths = [max(len(row[c]) for row in rows) for c in range(len(rows[0]))]
    lines = [f"{card.name}  ({len(card.rules)} rules)", ""]
    lines += [
        "  ".join(cell.ljust(w) for cell, w in zip(row, widths, strict=True)).rstrip()
        for row in rows
    ]
    return "\n".join(lines)


def rule_details(card: Card, which) -> str:
    """One rule in full, with every line numbered so it can be removed by number."""
    i = find_rule(card, which)
    rule = card.rules[i]
    lines = [f"{i + 1}. {rule.name}", f"   Applies to: {rule.applies_to or scorer.EVERY_PHOTO}"]
    for kind, label in scorer.LINE_KINDS.items():
        for n, text in enumerate(getattr(rule, kind), 1):
            lines.append(f"   {label} {n}: {text}")
    return "\n".join(lines)


def _as_list(value) -> list[str]:
    return [value] if isinstance(value, str) else list(value or [])


def edit_card(
    card: Card,
    *,
    new_rules=(),
    applies_to=None,
    add_meets=None,
    add_misses=None,
    add_mixed=None,
    add_not_a_fault=None,
    remove_lines=None,
    rename=None,
    remove_rules=(),
    name: str | None = None,
) -> Card:
    """A new card with the changes. Each dict maps a rule (name or number) to its change:

    - `new_rules`: names of new, empty rules, filled by the add_* arguments in the same call.
    - `applies_to`: the kind of photo, or "every photo".
    - `add_meets`, `add_misses`, `add_mixed`, `add_not_a_fault`: a line or a list of lines.
    - `remove_lines`: a line to drop, like "misses 2" (see `rule_details` for the numbers).
    - `rename`: the new name. `remove_rules`: rules to delete. `name`: a new card name.

    Changes run in that order, and the result is checked like any card, so a rule left
    without a Meets or Misses line is refused.
    """
    rules = [
        {
            "name": r.name,
            "applies_to": r.applies_to,
            **{kind: list(getattr(r, kind)) for kind in scorer.LINE_KINDS},
        }
        for r in card.rules
    ]

    def pick(which) -> dict:
        text = str(which).strip()
        if text.isdigit() and 1 <= int(text) <= len(rules):
            return rules[int(text) - 1]
        for rule in rules:
            if rule["name"].casefold() == text.casefold():
                return rule
        raise InvalidCard(
            [f"no rule '{text}' (use a rule name or a number from 1 to {len(rules)})"]
        )

    for new in _as_list(new_rules):
        if any(r["name"].casefold() == new.strip().casefold() for r in rules):
            raise InvalidCard([f"there is already a rule called '{new.strip()}'"])
        rules.append(
            {"name": new.strip(), "applies_to": None, **{k: [] for k in scorer.LINE_KINDS}}
        )
    for which, text in (applies_to or {}).items():
        pick(which)["applies_to"] = scorer.applies_to(text)
    for kind, changes in (
        ("meets", add_meets),
        ("misses", add_misses),
        ("mixed", add_mixed),
        ("not_a_fault", add_not_a_fault),
    ):
        for which, lines in (changes or {}).items():
            pick(which)[kind] += [line.strip() for line in _as_list(lines)]
    labels = {label.casefold(): kind for kind, label in scorer.LINE_KINDS.items()}
    labels.update({kind.replace("_", " "): kind for kind in scorer.LINE_KINDS})
    drops: list[tuple[dict, str, int]] = []
    for which, spec in (remove_lines or {}).items():
        rule = pick(which)
        for item in _as_list(spec):
            label, _, number = item.strip().rpartition(" ")
            kind = labels.get(label.strip().casefold())
            if kind is None or not number.isdigit():
                raise InvalidCard([f"say which line to remove like 'misses 2', not '{item}'"])
            if not 1 <= int(number) <= len(rule[kind]):
                raise InvalidCard(
                    [f"rule '{rule['name']}' has no {scorer.LINE_KINDS[kind]} {number}"]
                )
            drops.append((rule, kind, int(number) - 1))
    for rule, kind, index in sorted(drops, key=lambda d: -d[2]):  # last first, numbers stay right
        del rule[kind][index]
    picked_renames = [(pick(which), new.strip()) for which, new in (rename or {}).items()]
    for rule, new in picked_renames:
        rule["name"] = new
    doomed = [id(pick(which)) for which in _as_list(remove_rules)]
    rules = [r for r in rules if id(r) not in doomed]
    return Card(name=name or card.name, rules=[Rule(**r) for r in rules])
