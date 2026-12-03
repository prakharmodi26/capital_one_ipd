"""A brand's photo rules, written in code.

    card = Card(name="Capital One photography", rules=[
        Rule(
            name="Bright, natural light",
            applies_to=None,  # every photo
            meets=["The scene is bright and evenly lit, like daylight."],
            misses=["Shadows across faces are dark and hard-edged."],
            mixed=["The light is mostly natural, but a small area has hard shadows."],
            not_a_fault=["Soft, gradual shadows that give faces shape are fine."],
        ),
    ])

A card can also be a Markdown guideline in the Alignly app's format, read with plain code
(no model): see `card_from_markdown`.

The model reads each rule as written: its name and its Meets, Misses, Mixed and Not a fault
lines. Each rule gets a hidden id made from its name; it names the rule inside the model call
and is never shown.
"""

from __future__ import annotations

import hashlib
import json
import re
import runpy
import sys
from dataclasses import dataclass, field
from pathlib import Path

from alignlyphotos import scorer


class InvalidCard(ValueError):
    """A rule or card is not usable. `problems` says why."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems)[:600])
        self.problems = problems


def _lines(value) -> tuple[str, ...]:
    if isinstance(value, str):  # a lone string would otherwise become one line per character
        return (value,)
    return tuple(value or ())


@dataclass(frozen=True)
class Rule:
    """One rule. `applies_to` is the kind of photo it judges, or None for every photo.
    `meets` and `misses` need at least one line each; `mixed` and `not_a_fault` are optional.
    """

    name: str
    applies_to: str | None = None
    meets: tuple[str, ...] = ()
    misses: tuple[str, ...] = ()
    mixed: tuple[str, ...] = ()
    not_a_fault: tuple[str, ...] = ()

    def __post_init__(self):
        for kind in scorer.LINE_KINDS:
            object.__setattr__(self, kind, _lines(getattr(self, kind)))
        if isinstance(self.applies_to, str):
            object.__setattr__(self, "applies_to", scorer.applies_to(self.applies_to))
        problems = _rule_problems(self)
        if problems:
            raise InvalidCard(problems)


def _rule_problems(rule: Rule) -> list[str]:
    name = rule.name if isinstance(rule.name, str) else ""
    label = f"rule '{name.strip()}'" if name.strip() else "a rule"
    problems = []
    if not _is_line(name):
        problems.append(f"{label}: give it a name on one line")
    if rule.applies_to is not None and not _is_line(rule.applies_to):
        problems.append(f"{label}: applies_to must be text on one line, or None")
    for kind, title in scorer.LINE_KINDS.items():
        lines = getattr(rule, kind)
        if kind in scorer.REQUIRED_LINES and not lines:
            problems.append(f"{label}: needs at least one {title} line")
        if not all(_is_line(line) for line in lines):
            problems.append(f"{label}: every {title} line must be non-empty text on one line")
    return problems


def _is_line(text) -> bool:
    return isinstance(text, str) and bool(text.strip()) and "\n" not in text and "\r" not in text


@dataclass(frozen=True)
class Card:
    """A brand's name and all its rules. Rule names must be unique."""

    name: str
    rules: tuple[Rule, ...] = ()
    _ids: tuple[str, ...] = field(default=(), init=False, repr=False, compare=False)

    def __post_init__(self):
        object.__setattr__(self, "rules", tuple(self.rules))
        problems = []
        if not _is_line(self.name):
            problems.append("give the card a name on one line")
        if not self.rules:
            problems.append("a card needs at least one rule")
        if not all(isinstance(rule, Rule) for rule in self.rules):
            problems.append("every rule must be a Rule")
            raise InvalidCard(problems)
        if problems:
            raise InvalidCard(problems)
        used: set[str] = set()
        object.__setattr__(self, "_ids", tuple(scorer.rule_id(r.name, used) for r in self.rules))
        problems = scorer.validate_card(self.to_dict())  # the app's rules: unique names, lengths
        if problems:
            raise InvalidCard(problems)

    def to_dict(self) -> dict:
        """The card as the scorer and the Alignly app store it (card-meta-4), ids included."""
        return {
            "card_version": scorer.CARD_VERSION,
            "rules": [
                {
                    "id": rule_id,
                    "name": rule.name,
                    "applies_to": rule.applies_to,
                    **{kind: list(getattr(rule, kind)) for kind in scorer.LINE_KINDS},
                }
                for rule_id, rule in zip(self._ids, self.rules, strict=True)
            ],
        }

    def fingerprint(self) -> str:
        """A short hash of the name and every rule, to tell card versions apart."""
        data = json.dumps([self.name, self.to_dict()], sort_keys=True).encode()
        return hashlib.sha256(data).hexdigest()[:16]

    def ids_by_name(self) -> dict[str, str]:
        return {rule.name: rule_id for rule_id, rule in zip(self._ids, self.rules, strict=True)}


_LABELS = {title.casefold(): kind for kind, title in scorer.LINE_KINDS.items()}
_LABELLED = re.compile(r"^(meets|misses|mixed|not a fault)[ \t]*:[ \t]*(.+)$", re.I)
_HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)\s*$")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_APPLIES = re.compile(r"^ {0,3}Applies to:[ \t]*(.+?)\s*$", re.I)
_BULLET = re.compile(r"^ {0,3}[-*+][ \t]+(.+?)\s*$")


def read_markdown(text: str) -> tuple[str | None, list[dict], list[str]]:
    """The title, the rules and the lines that were not used, from a Markdown guideline in the
    Alignly app's format. Same steps as the app's guideline reader (guidelineRules.js):

        # Brand photography rules
        ## Bright, natural light
        Applies to: every photo
        - Meets: The scene is bright and evenly lit.
        - Misses: Large parts of the photo are dark.
        - Mixed: ...         (optional)
        - Not a fault: ...   (optional)

    A `## ` heading starts a rule. A heading with no labelled bullet is not a rule.
    """
    title, rules, unplaced = None, [], []
    block = None
    fence = None

    def finish():
        nonlocal block
        if block is None:
            return
        if any(block["lines"][kind] for kind in scorer.LINE_KINDS):
            applies = block["applies"]
            rules.append(
                {
                    "name": block["name"],
                    "applies_to": applies[0] if applies else None,
                    **block["lines"],
                }
            )
            unplaced.extend(f"Applies to: {a}" for a in applies[1:])
            unplaced.extend(block["extra"])
        else:
            unplaced.append("\n".join(block["source"]))
        block = None

    for line in re.split(r"\r\n?|\n", text):
        if not line.strip():
            continue
        marker = _FENCE.match(line)
        if fence or marker:
            if not fence:
                fence = marker.group(1)
            elif marker and marker.group(1).startswith(fence) and not marker.group(2).strip():
                fence = None
            if block:
                block["source"].append(line)
                block["extra"].append(line)
            else:
                unplaced.append(line)
            continue
        heading = _HEADING.match(line)
        if heading:
            finish()
            level, name = heading.group(1), heading.group(2).strip()
            if level == "##" and name:
                block = {
                    "name": name,
                    "applies": [],
                    "extra": [],
                    "source": [line],
                    "lines": {kind: [] for kind in scorer.LINE_KINDS},
                }
            elif level == "#" and title is None and not rules and not unplaced:
                title = name
            else:
                unplaced.append(line)
        elif block:
            block["source"].append(line)
            applies = _APPLIES.match(line)
            bullet = _BULLET.match(line)
            point = _LABELLED.match(bullet.group(1)) if bullet else None
            if applies and applies.group(1).strip():
                block["applies"].append(applies.group(1).strip())
            elif point:
                block["lines"][_LABELS[point.group(1).casefold()]].append(point.group(2).strip())
            else:
                block["extra"].append(line)
        else:
            unplaced.append(line)
    finish()
    return title, rules, unplaced


def card_from_markdown(text: str, name: str | None = None) -> Card:
    """A card from a Markdown guideline (see `read_markdown`). `name` defaults to the `# `
    title. Lines that are not part of a rule are left out; `read_markdown` lists them."""
    title, rules, _ = read_markdown(text)
    if not rules:
        raise InvalidCard(
            [
                "no rules found: start each rule with '## Rule name' and add '- Meets:' and "
                "'- Misses:' lines"
            ]
        )
    return Card(name=name or title or "Brand photography rules", rules=[Rule(**r) for r in rules])


def load_card(path) -> Card:
    """The card in a file. A .md file is a Markdown guideline, read with plain code (see
    `card_from_markdown`); lines it could not use are listed on stderr. A .py file is run and
    must define `card = Card(...)`: only load Python files you trust."""
    path = Path(path)
    if not path.is_file():
        raise InvalidCard([f"no card file at {path}"])
    if path.suffix.lower() in (".md", ".markdown", ".txt"):
        text = path.read_text(encoding="utf-8-sig")
        title, _, unplaced = read_markdown(text)
        card = card_from_markdown(text, name=title or path.stem)
        if unplaced:
            print(
                f"{path.name}: {len(unplaced)} line(s) are not part of a rule and were left out:",
                file=sys.stderr,
            )
            for line in unplaced[:10]:
                print(f"  {line.splitlines()[0][:100]}", file=sys.stderr)
        return card
    card = runpy.run_path(str(path)).get("card")
    if not isinstance(card, Card):
        raise InvalidCard([f"{path.name} must define `card = Card(...)`"])
    return card
