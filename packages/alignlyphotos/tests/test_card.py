import pytest

from alignlyphotos import Card, InvalidCard, Rule, load_card, scorer
from conftest import make_card

LINES = {"meets": ["Bright."], "misses": ["Dark."]}


def test_every_photo_is_none_and_lines_become_tuples():
    rule = Rule(name="Light", applies_to="Every photo.", **LINES)
    assert rule.applies_to is None
    assert rule.meets == ("Bright.",) and rule.mixed == ()
    assert Rule(name="Light", meets="Bright.", misses="Dark.").meets == ("Bright.",)


@pytest.mark.parametrize(
    "kwargs, problem",
    [
        ({"name": " ", **LINES}, "give it a name"),
        ({"name": "Light", "meets": ["Bright."]}, "needs at least one Misses line"),
        ({"name": "Light", "misses": ["Dark."]}, "needs at least one Meets line"),
        ({"name": "Light", "meets": ["Bright."], "misses": [""]}, "every Misses line"),
        ({"name": "Light", **LINES, "mixed": ["Two\nlines"]}, "every Mixed line"),
        ({"name": "Line\nbreak", **LINES}, "give it a name"),
        ({"name": "Light", **LINES, "applies_to": "a\nb"}, "applies_to"),
    ],
)
def test_rule_problems_are_caught_at_construction(kwargs, problem):
    with pytest.raises(InvalidCard, match=problem):
        Rule(**kwargs)


def test_card_needs_rules_and_unique_names():
    with pytest.raises(InvalidCard, match="at least one rule"):
        Card(name="Brand", rules=[])
    with pytest.raises(InvalidCard, match="unique: Light"):
        Card(name="Brand", rules=[Rule(name="Light", **LINES), Rule(name="light ", **LINES)])
    with pytest.raises(InvalidCard, match="must be a Rule"):
        Card(name="Brand", rules=[{"name": "Light"}])
    with pytest.raises(InvalidCard, match="name/maxLength|too long"):
        Card(name="Brand", rules=[Rule(name="x" * 81, **LINES)])


def test_ids_are_made_from_names_and_stay_hidden():
    card = make_card()
    data = card.to_dict()
    assert [r["id"] for r in data["rules"]] == [
        "bright_natural_light",
        "real_unposed_moments",
        "no_illustration_on_the_photo",
    ]
    assert scorer.validate_card(data) == []
    assert "bright_natural_light" not in repr(card)
    assert data["rules"][0]["applies_to"] is None


def test_fingerprint_changes_with_any_rule_line():
    card = make_card()
    changed = Card(
        name=card.name,
        rules=[Rule(name=card.rules[0].name, meets=["Other."], misses=["Dark."]), *card.rules[1:]],
    )
    assert card.fingerprint() == make_card().fingerprint() != changed.fingerprint()


def test_load_card_from_a_python_file(card_file, tmp_path):
    card = load_card(card_file)
    assert card.name == "Test brand" and card.rules[0].name == "Bright, natural light"
    other = tmp_path / "other.py"
    other.write_text("brand = 1\n")
    with pytest.raises(InvalidCard, match="must define"):
        load_card(other)
    with pytest.raises(InvalidCard, match="no card file"):
        load_card(tmp_path / "missing.py")
