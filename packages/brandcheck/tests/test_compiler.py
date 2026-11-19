import pytest

from brandcheck import cards
from brandcheck.compiler import CompileFailed, compile_card
from conftest import FakeModel

GUIDELINE = "# Lighting\n\nPhotos must be bright and readable.\n"


def compiled(card):
    return {k: card[k] for k in ("fields", "mood_axes", "not_compiled")}


def test_valid_card_on_first_try(card):
    model = FakeModel(card_replies=[compiled(card)])
    result = compile_card(GUIDELINE, model)
    assert result["attempts"] == 1
    assert result["card"]["guideline_hash"] == cards.guideline_hash(GUIDELINE)
    assert cards.validate_card(result["card"], GUIDELINE) == []


def test_retries_and_tells_the_model_what_was_wrong(card):
    model = FakeModel(card_replies=["not json", compiled(card)])
    result = compile_card(GUIDELINE, model)
    assert result["attempts"] == 2
    second_prompt = model.calls[1]["messages"][1]["content"]
    assert "previous card was rejected" in second_prompt


def test_gives_up_after_the_last_try():
    model = FakeModel(card_replies=["not json", "{}", "[]"])
    with pytest.raises(CompileFailed):
        compile_card(GUIDELINE, model, tries=3)
    assert len(model.calls) == 3


def test_too_long_guideline_is_refused_before_any_call():
    model = FakeModel()
    with pytest.raises(ValueError):
        compile_card("x" * 70_000, model)
    assert model.calls == []
