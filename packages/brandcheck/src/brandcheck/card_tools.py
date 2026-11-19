"""Review a card as a table and change weights or must-pass rules without editing JSON."""

from __future__ import annotations

import copy
import difflib

from brandcheck import cards
from brandcheck.check import InvalidCard, load_card

WEIGHTS = ("low", "medium", "high")
YES = {"yes", "y", "true", "1"}
NO = {"no", "n", "false", "0"}


def card_table(card: dict, *, details: str | None = None) -> str:
    """The card as plain text: one line per criterion, then mood words and anything the
    guideline had that did not become a criterion. With `details`, the full text of one
    criterion instead (definition, guideline quote, what each score means)."""
    card = load_card(card)
    if details:
        return _details(_find(card, details))

    width = max(len(f["name"]) for f in card["fields"])
    lines = [f"{'#':>3}  {'Rule':<{width}}  {'Weight':<6}  {'Must-pass':<9}  Id"]
    for n, f in enumerate(card["fields"], 1):
        must = "yes" if f["must_pass"] else ""
        lines.append(f"{n:>3}  {f['name']:<{width}}  {f['weight']:<6}  {must:<9}  {f['id']}")
    must_count = sum(f["must_pass"] for f in card["fields"])
    lines.append("")
    lines.append(f"{len(card['fields'])} rules, {must_count} must-pass.")
    if card["mood_axes"]:
        words = ", ".join(f"{a['positive_word']} / {a['opposite_word']}" for a in card["mood_axes"])
        lines.append(f"Mood words: {words}")
    if card["not_compiled"]:
        lines.append("Not turned into rules:")
        for item in card["not_compiled"]:
            lines.append(f"  - {_text(item)}")
    return "\n".join(lines)


def _details(f: dict) -> str:
    lines = [
        f"{f['name']} ({f['id']})",
        f"Weight: {f['weight']}    Must-pass: {'yes' if f['must_pass'] else 'no'}",
        "",
        f"Definition: {f['definition']}",
        "",
        f"Guideline says: {f.get('guideline_quote', '')}",
        "",
        "What each score means:",
    ]
    for level in cards.SCORES:
        if level in f.get("anchors", {}):
            lines.append(f"  {level:>3}  {f['anchors'][level]}")
    return "\n".join(lines)


def _text(item) -> str:
    if isinstance(item, dict):
        return f'"{item.get("guideline_quote", "")}" ({item.get("reason", "")})'
    return str(item)


def _find(card: dict, criterion_id: str) -> dict:
    for f in card["fields"]:
        if f["id"] == criterion_id:
            return f
    ids = [f["id"] for f in card["fields"]]
    close = difflib.get_close_matches(criterion_id, ids, n=3)
    hint = f" Did you mean: {', '.join(close)}?" if close else ""
    raise ValueError(f"no rule with id '{criterion_id}'.{hint}")


def edit_card(card: dict, *, weights: dict | None = None, must_pass: dict | None = None) -> dict:
    """A copy of the card with new weights and must-pass settings, checked before it is
    returned. `weights` maps id to low, medium or high. `must_pass` maps id to True/False or
    yes/no. Raises ValueError for an unknown id or value, InvalidCard if the result is not valid.
    """
    card = copy.deepcopy(load_card(card))
    for criterion_id, weight in (weights or {}).items():
        weight = str(weight).strip().lower()
        if weight not in WEIGHTS:
            raise ValueError(
                f"weight for '{criterion_id}' must be low, medium or high, not '{weight}'"
            )
        _find(card, criterion_id)["weight"] = weight
    for criterion_id, value in (must_pass or {}).items():
        _find(card, criterion_id)["must_pass"] = _yes_no(value, criterion_id)
    problems = cards.validate_card(card)
    if problems:
        raise InvalidCard(problems)
    return card


def _yes_no(value, criterion_id: str) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in YES:
        return True
    if text in NO:
        return False
    raise ValueError(f"must-pass for '{criterion_id}' must be yes or no, not '{value}'")


def parse_pairs(items, what: str) -> dict:
    """Turn ["id=value", ...] from the command line into {"id": "value"}."""
    pairs = {}
    for item in items or []:
        if "=" not in item:
            raise ValueError(f"{what} needs id=value, got '{item}'")
        key, value = item.split("=", 1)
        pairs[key.strip()] = value.strip()
    return pairs
