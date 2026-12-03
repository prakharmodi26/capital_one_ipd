import pytest

from alignlyphotos import InvalidCard, card_from_markdown, load_card, read_markdown
from alignlyphotos.cli import main
from conftest import ScoreByPhotoModel

GUIDELINE = """# Capital One photography rules

Intro text that is not a rule.

## Bright, natural light
Applies to: every photo
- Meets: The scene is bright and evenly lit.
- Misses: Shadows across faces are dark and hard-edged.
- Misses: Large parts of the photo are dark.
- Mixed: A small area has hard shadows.
- Not a fault: Soft shadows are fine.

## Real, unposed moments
Applies to: lifestyle photos of people
* meets: People are caught in a real activity.
+ MISSES: People pose for the camera.
A note under the rule.

## Just a heading
Some text.
"""


def test_reads_rules_like_the_app():
    title, rules, unplaced = read_markdown(GUIDELINE)
    assert title == "Capital One photography rules"
    assert rules == [
        {
            "name": "Bright, natural light",
            "applies_to": "every photo",
            "meets": ["The scene is bright and evenly lit."],
            "misses": [
                "Shadows across faces are dark and hard-edged.",
                "Large parts of the photo are dark.",
            ],
            "mixed": ["A small area has hard shadows."],
            "not_a_fault": ["Soft shadows are fine."],
        },
        {
            "name": "Real, unposed moments",
            "applies_to": "lifestyle photos of people",
            "meets": ["People are caught in a real activity."],
            "misses": ["People pose for the camera."],
            "mixed": [],
            "not_a_fault": [],
        },
    ]
    assert unplaced == [
        "Intro text that is not a rule.",
        "A note under the rule.",
        "## Just a heading\nSome text.",
    ]


def test_card_from_markdown():
    card = card_from_markdown(GUIDELINE)
    assert card.name == "Capital One photography rules"
    assert [r.name for r in card.rules] == ["Bright, natural light", "Real, unposed moments"]
    assert card.rules[0].applies_to is None  # "every photo" is stored as None
    assert card_from_markdown(GUIDELINE, name="Other").name == "Other"


def test_rule_without_misses_or_no_rules_is_refused():
    with pytest.raises(InvalidCard, match="Misses"):
        card_from_markdown("## Light\n- Meets: Bright.\n")
    with pytest.raises(InvalidCard, match="no rules found"):
        card_from_markdown("# Title\nJust text.\n")


def test_load_card_reads_md_and_lists_left_out_lines(tmp_path, capsys):
    path = tmp_path / "guideline.md"
    path.write_text(GUIDELINE, encoding="utf-8")
    card = load_card(path)
    assert len(card.rules) == 2
    assert "3 line(s) are not part of a rule" in capsys.readouterr().err
    (tmp_path / "plain.md").write_text("## Light\n- Meets: Bright.\n- Misses: Dark.\n")
    assert load_card(tmp_path / "plain.md").name == "plain"


def test_cli_checks_with_a_markdown_card(tmp_path, photo_folder, capsys):
    path = tmp_path / "guideline.md"
    path.write_text(
        "## Bright, natural light\n- Meets: Bright.\n- Misses: Dark.\n", encoding="utf-8"
    )
    args = ["check", str(photo_folder / "b_dark.png"), "--card", str(path)]
    assert main(args, model=ScoreByPhotoModel()) == 0
    assert "Bright, natural light" in capsys.readouterr().out
