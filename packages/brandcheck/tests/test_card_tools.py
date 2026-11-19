import json

import pytest

from brandcheck import card_table, edit_card
from brandcheck.cli import main


def test_table_lists_every_rule(card):
    table = card_table(card)
    for f in card["fields"]:
        assert f["name"] in table and f["id"] in table
    must = sum(f["must_pass"] for f in card["fields"])
    assert f"{len(card['fields'])} rules, {must} must-pass." in table
    assert "Mood words: authentic / artificial" in table


def test_details_show_what_each_score_means(card):
    text = card_table(card, details="brand_palette_compatibility")
    assert "Weight: high    Must-pass: yes" in text
    for level in ("100", "75", "50", "25", "0"):
        assert f"  {level:>3}  " in text


def test_unknown_rule_suggests_close_ids(card):
    with pytest.raises(ValueError, match="Did you mean: brand_palette_compatibility"):
        card_table(card, details="brand_palete_compatibility")


def test_edit_changes_a_copy(card):
    edited = edit_card(
        card,
        weights={"product_presentation": "LOW"},
        must_pass={"brand_palette_compatibility": "no"},
    )
    rule = {f["id"]: f for f in edited["fields"]}
    assert rule["product_presentation"]["weight"] == "low"
    assert rule["brand_palette_compatibility"]["must_pass"] is False
    original = {f["id"]: f for f in card["fields"]}
    assert original["brand_palette_compatibility"]["must_pass"] is True


@pytest.mark.parametrize(
    "weights, must_pass, message",
    [
        ({"product_presentation": "huge"}, None, "low, medium or high"),
        (None, {"product_presentation": "maybe"}, "yes or no"),
        ({"no_such_rule": "low"}, None, "no rule with id"),
    ],
)
def test_bad_edits_are_refused(card, weights, must_pass, message):
    with pytest.raises(ValueError, match=message):
        edit_card(card, weights=weights, must_pass=must_pass)


def test_cli_show_and_edit(card, tmp_path, capsys):
    path = tmp_path / "card.json"
    path.write_text(json.dumps(card))
    assert main(["show-card", str(path)]) == 0
    assert "Brand palette compatibility" in capsys.readouterr().out

    out = tmp_path / "edited.json"
    code = main(
        [
            "edit-card",
            str(path),
            "--must-pass",
            "brand_palette_compatibility=no",
            "--weight",
            "product_presentation=low",
            "-o",
            str(out),
        ]
    )
    assert code == 0
    edited = {f["id"]: f for f in json.loads(out.read_text())["fields"]}
    assert edited["brand_palette_compatibility"]["must_pass"] is False
    assert json.loads(path.read_text()) == card  # original untouched with -o


def test_cli_edit_with_nothing_to_change(card, tmp_path, capsys):
    path = tmp_path / "card.json"
    path.write_text(json.dumps(card))
    assert main(["edit-card", str(path)]) == 1


def test_cli_edit_bad_value(card, tmp_path, capsys):
    path = tmp_path / "card.json"
    path.write_text(json.dumps(card))
    assert main(["edit-card", str(path), "--weight", "product_presentation"]) == 1
    assert "id=value" in capsys.readouterr().err
