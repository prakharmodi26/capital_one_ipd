from brandcheck import cards


def test_sample_card_is_valid(card):
    assert cards.validate_card(card) == []


def test_duplicate_ids_are_rejected(card):
    card["fields"].append(dict(card["fields"][0]))
    assert any("duplicate ids" in p for p in cards.validate_card(card))


def test_card_must_match_its_guideline(card):
    problems = cards.validate_card(card, "# Some other guideline\n")
    assert any("guideline_hash mismatch" in p for p in problems)


def test_hash_ignores_line_endings_and_outer_spaces():
    assert cards.guideline_hash("a\r\nb") == cards.guideline_hash("  a\nb  \n")
