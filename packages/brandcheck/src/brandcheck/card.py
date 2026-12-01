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

The model reads each rule as written: its name and its Meets, Misses, Mixed and Not a fault
lines. Each rule gets a hidden id made from its name; it names the rule inside the model call
and is never shown.
"""

from __future__ import annotations

import hashlib
import json
import runpy
from dataclasses import dataclass, field
from pathlib import Path

from brandcheck import scorer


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
        keys = [rule.name.strip().casefold() for rule in self.rules]
        repeated = sorted(
            {r.name.strip() for r, key in zip(self.rules, keys, strict=True) if keys.count(key) > 1}
        )
        if repeated:
            problems.append(f"rule names must be unique: {', '.join(repeated)}")
        if problems:
            raise InvalidCard(problems)
        used: set[str] = set()
        object.__setattr__(self, "_ids", tuple(scorer.rule_id(r.name, used) for r in self.rules))
        problems = scorer.validate_card(self.to_dict())  # the app's own limits (lengths, 60 rules)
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


def load_card(path) -> Card:
    """Run a Python file and return the `card` it defines. Only load files you trust: this
    runs the file's code."""
    path = Path(path)
    if not path.is_file():
        raise InvalidCard([f"no card file at {path}"])
    card = runpy.run_path(str(path)).get("card")
    if not isinstance(card, Card):
        raise InvalidCard([f"{path.name} must define `card = Card(...)`"])
    return card
