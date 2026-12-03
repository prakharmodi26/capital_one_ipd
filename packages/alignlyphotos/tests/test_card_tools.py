import pytest

from alignlyphotos import (
    Card,
    InvalidCard,
    Rule,
    card_from_markdown,
    card_table,
    card_to_markdown,
    edit_card,
    load_card,
    rule_details,
    save_card,
)
from alignlyphotos.cli import main

CARD = Card(
    name="Test brand",
    rules=[
        Rule(
            name="Bright, natural light",
            meets=["Bright."],
            misses=["Dark.", "Blown out."],
            mixed=["Somewhat dim."],
        ),
        Rule(
            name="Real moments",
            applies_to="lifestyle photos",
            meets=["Real."],
            misses=["Posed."],
            not_a_fault=["A glance is fine."],
        ),
    ],
)


def test_markdown_round_trip():
    again = card_from_markdown(card_to_markdown(CARD))
    assert again == CARD
    assert again.fingerprint() == CARD.fingerprint()


def test_table_and_details():
    table = card_table(CARD)
    assert "Test brand  (2 rules)" in table
    assert "2  Real moments           lifestyle photos" in table
    details = rule_details(CARD, "bright, NATURAL light")
    assert "Misses 2: Blown out." in details
    assert rule_details(CARD, 2).startswith("2. Real moments")
    with pytest.raises(InvalidCard, match="no rule 'Nope'"):
        rule_details(CARD, "Nope")


def test_edit_card_changes_in_order():
    edited = edit_card(
        CARD,
        new_rules=["Smiles"],
        applies_to={"1": "outdoor photos", "Real moments": "every photo"},
        add_misses={"Bright, natural light": "Mostly black.", "Smiles": ["Nobody smiles."]},
        add_meets={"smiles": "People smile."},
        remove_lines={"1": ["misses 1", "mixed 1"]},
        rename={"2": "Unposed moments"},
        remove_rules=[],
        name="New name",
    )
    first, second, third = edited.rules
    assert edited.name == "New name"
    assert first.applies_to == "outdoor photos"
    assert first.misses == ("Blown out.", "Mostly black.") and first.mixed == ()
    assert second.name == "Unposed moments" and second.applies_to is None
    assert third == Rule(name="Smiles", meets=["People smile."], misses=["Nobody smiles."])
    assert CARD.rules[0].misses == ("Dark.", "Blown out.")  # the original is untouched
    assert len(edit_card(CARD, remove_rules=["Real moments"]).rules) == 1


def test_edit_card_refuses_bad_changes():
    with pytest.raises(InvalidCard, match="needs at least one Meets"):
        edit_card(CARD, new_rules=["Empty"])
    with pytest.raises(InvalidCard, match="already a rule"):
        edit_card(CARD, new_rules=["real MOMENTS"])
    with pytest.raises(InvalidCard, match="has no Misses 5"):
        edit_card(CARD, remove_lines={"1": "misses 5"})
    with pytest.raises(InvalidCard, match="like 'misses 2'"):
        edit_card(CARD, remove_lines={"1": "the second one"})
    with pytest.raises(InvalidCard, match="needs at least one Misses"):
        edit_card(CARD, remove_lines={"2": "misses 1"})


def test_cli_show_and_edit(tmp_path, capsys):
    path = save_card(CARD, tmp_path / "card.md")
    assert main(["show-card", str(path)]) == 0
    assert "Real moments" in capsys.readouterr().out
    assert main(["show-card", str(path), "--rule", "1"]) == 0
    assert "Misses 2: Blown out." in capsys.readouterr().out

    args = [
        "edit-card",
        str(path),
        "--add-misses",
        "1=Mostly black.",
        "--remove-line",
        "1=misses 1",
        "--rename",
        "Real moments=Unposed",
        "--add-rule",
        "Smiles",
        "--add-meets",
        "Smiles=Smiling.",
        "--add-misses",
        "Smiles=Frowning.",
    ]
    assert main(args) == 0
    edited = load_card(path)
    assert [r.name for r in edited.rules] == ["Bright, natural light", "Unposed", "Smiles"]
    assert edited.rules[0].misses == ("Blown out.", "Mostly black.")

    other = tmp_path / "copy.md"
    assert main(["edit-card", str(path), "-o", str(other), "--remove-rule", "Smiles"]) == 0
    assert len(load_card(other).rules) == 2 and len(load_card(path).rules) == 3


def test_cli_edit_errors(tmp_path, capsys):
    path = save_card(CARD, tmp_path / "card.md")
    assert main(["edit-card", str(path), "--add-meets", "no equals sign"]) == 1
    assert "needs RULE=TEXT" in capsys.readouterr().err
    assert main(["edit-card", str(path), "--remove-line", "1=misses 9"]) == 1
    assert "has no Misses 9" in capsys.readouterr().err
    assert load_card(path) == CARD  # nothing written after an error

    py = tmp_path / "card.py"
    py.write_text(
        "from alignlyphotos import Card, Rule\n"
        "card = Card(name='P', rules=[Rule(name='A', meets=['x'], misses=['y'])])\n"
    )
    assert main(["edit-card", str(py), "--add-meets", "A=z"]) == 1
    assert "is a Python card" in capsys.readouterr().err
    assert main(["edit-card", str(py), "-o", str(tmp_path / "p.md"), "--add-meets", "A=z"]) == 0
    assert load_card(tmp_path / "p.md").rules[0].meets == ("x", "z")
