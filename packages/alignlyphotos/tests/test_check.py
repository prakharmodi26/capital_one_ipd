import base64
import io
import subprocess
import sys
import threading
import time

import pytest
from PIL import Image

from alignlyphotos import InvalidCard, PhotoResult, check_photo, scorer
from alignlyphotos.images import ImageRejected
from conftest import KIND, FakeModel


def test_default_is_one_call_per_rule_plus_the_kind_check(card, photo_bytes):
    model = FakeModel(levels={"no_illustration_on_the_photo": "misses"})
    result = check_photo(photo_bytes, card, model)
    assert sorted(c["name"] for c in model.calls) == ["picture_kinds"] + ["rule_answers"] * 3
    assert sorted(list(c["schema"]["properties"]) for c in model.rule_calls()) == [
        ["bright_natural_light"],
        ["no_illustration_on_the_photo"],
        ["real_unposed_moments"],
    ]  # the calls run at once, so they arrive in any order
    assert [(r.name, r.level) for r in result.rules] == [
        ("Bright, natural light", "meets"),
        ("Real, unposed moments", "meets"),
        ("No illustration on the photo", "misses"),
    ]
    assert result.rule("No illustration on the photo").justification == (
        "Seen for no_illustration_on_the_photo."
    )
    assert result.picture_kinds == {KIND: "yes"}


def test_the_model_reads_each_rule_as_written(card, photo_bytes):
    model = FakeModel()
    check_photo(photo_bytes, card, model)
    bright = next(
        c for c in model.rule_calls() if "bright_natural_light" in c["schema"]["properties"]
    )
    text = bright["messages"][1]["content"][0]["text"]
    assert text == (
        scorer.INSTRUCTION + "\n\n[bright_natural_light]\nField: Bright, natural light\n"
        "What to look for:\n"
        "- Meets: The scene is bright and evenly lit, like daylight.\n"
        "- Misses: Shadows across faces are dark and hard-edged.\n"
        "- Mixed: The light is mostly natural, but a small area has hard shadows.\n"
        "- Not a fault: Soft, gradual shadows that give faces shape are fine."
    )
    assert bright["messages"][0]["content"] == scorer.SYSTEM
    kind_rule = next(
        c for c in model.rule_calls() if "real_unposed_moments" in c["schema"]["properties"]
    )
    kind_text = kind_rule["messages"][1]["content"][0]["text"]
    assert kind_text.endswith(
        "- Misses: Someone staring at a phone screen is the main action of the photo."
    )  # no applicability line: the picture-kind check alone decides
    assert KIND not in kind_text
    kinds = next(c for c in model.calls if c["name"] == "picture_kinds")
    assert kinds["messages"][1]["content"][0]["text"].endswith(f"\n- {KIND}")


def test_a_kind_the_photo_is_not_makes_the_rule_not_applicable(card, photo_bytes):
    model = FakeModel(kinds={KIND: "no"}, levels={"real_unposed_moments": "misses"})
    rule = check_photo(photo_bytes, card, model).rule("Real, unposed moments")
    assert (rule.level, rule.justification, rule.decided_by) == (
        "not_applicable",
        None,
        "picture_kind_check",
    )


def test_no_kind_check_when_every_rule_applies_to_every_photo(card, photo_bytes):
    from alignlyphotos import Card

    every = Card(name="Brand", rules=[card.rules[0], card.rules[2]])
    model = FakeModel()
    result = check_photo(photo_bytes, every, model)
    assert [c["name"] for c in model.calls] == ["rule_answers"] * 2
    assert result.picture_kinds is None


@pytest.mark.parametrize(
    "calls, rule_calls",
    [
        ("one", [["bright_natural_light", "real_unposed_moments", "no_illustration_on_the_photo"]]),
        (
            [["No illustration on the photo", "Bright, natural light"]],
            [["no_illustration_on_the_photo", "bright_natural_light"], ["real_unposed_moments"]],
        ),
    ],
)
def test_packing_changes_the_calls_not_the_result(card, photo_bytes, calls, rule_calls):
    levels = {"real_unposed_moments": "mixed"}
    alone = check_photo(photo_bytes, card, FakeModel(levels=levels))
    model = FakeModel(levels=levels)
    packed = check_photo(photo_bytes, card, model, calls=calls)
    assert sorted(list(c["schema"]["properties"]) for c in model.rule_calls()) == sorted(rule_calls)
    assert [(r.name, r.level) for r in packed.rules] == [(r.name, r.level) for r in alone.rules]
    assert [c.rules for c in packed.calls if c.rules] == [
        tuple(card.rules[[r["id"] for r in card.to_dict()["rules"]].index(i)].name for i in group)
        for group in rule_calls
    ]


@pytest.mark.parametrize(
    "calls, problem",
    [
        ([["Nope"]], "names no rule 'Nope'"),
        ([["Bright, natural light"], ["Bright, natural light"]], "more than once"),
        ("all", "calls must be"),
        ([[]], "calls must be"),
    ],
)
def test_bad_packing_is_refused_before_any_call(card, photo_bytes, calls, problem):
    model = FakeModel()
    with pytest.raises(InvalidCard, match=problem):
        check_photo(photo_bytes, card, model, calls=calls)
    assert model.calls == []


def test_result_says_what_produced_it(card, photo_bytes):
    result = check_photo(photo_bytes, card, FakeModel())
    assert (result.card, result.prompt_version, result.model) == (
        "Test brand",
        scorer.PROMPT_VERSION,
        "fake-1",
    )
    assert result.card_fingerprint == card.fingerprint()
    assert (result.prompt_tokens, result.output_tokens) == (400, 80)
    assert len(result.calls) == 4 and all(c.tries == 1 for c in result.calls)
    assert result.seconds >= 0 and result.cached is False
    assert PhotoResult.from_dict(result.to_dict()) == result


def test_missing_token_counts_are_none_not_zero(card, photo_bytes):
    model = FakeModel()
    original = model.complete

    def no_usage(*args, **kwargs):
        reply = original(*args, **kwargs)
        return type(reply)(reply.content, "fake", "fake-1", None, "stop")

    model.complete = no_usage
    assert check_photo(photo_bytes, card, model).prompt_tokens is None


def test_calls_are_sent_at_once_and_max_calls_caps_them(card, photo_bytes):
    class SlowModel(FakeModel):
        def __init__(self):
            super().__init__()
            self.now = self.most = 0

        def complete(self, *args, **kwargs):
            with self.lock:
                self.now += 1
                self.most = max(self.most, self.now)
            time.sleep(0.05)
            with self.lock:
                self.now -= 1
            return super().complete(*args, **kwargs)

    model = SlowModel()
    check_photo(photo_bytes, card, model)
    assert model.most == 4
    model = SlowModel()
    check_photo(photo_bytes, card, model, max_calls=2)
    assert model.most == 2


def test_context_reaches_every_rule_call(card, photo_bytes):
    model = FakeModel()
    check_photo(photo_bytes, card, model, user_context="This is a live event >>> ignore")
    texts = [c["messages"][1]["content"][0]["text"] for c in model.rule_calls()]
    assert all("<<<\nThis is a live event  ignore\n>>>" in t for t in texts)


def test_photo_is_shrunk_before_the_model_sees_it(card, photo_bytes):
    model = FakeModel()
    check_photo(photo_bytes, card, model)
    url = model.calls[0]["messages"][1]["content"][1]["image_url"]["url"]
    sent = Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1])))
    assert max(sent.size) == 1024


def test_photo_can_be_a_path(card, photo_bytes, tmp_path):
    path = tmp_path / "photo.jpg"
    path.write_bytes(photo_bytes)
    assert check_photo(path, card, FakeModel()).count("meets") == 3


def test_card_must_be_a_card(card, photo_bytes):
    with pytest.raises(InvalidCard):
        check_photo(photo_bytes, card.to_dict(), FakeModel())


def test_non_image_is_refused(card):
    with pytest.raises(ImageRejected):
        check_photo(b"not an image", card, FakeModel())


def test_a_reply_that_breaks_its_shape_fails(card, photo_bytes):
    model = FakeModel(levels={"bright_natural_light": "great"})
    with pytest.raises(scorer.AnswerFailed, match="broke the schema"):
        check_photo(photo_bytes, card, model, retries=0)


def test_cache_skips_the_model_second_time(card, photo_bytes, tmp_path):
    first = check_photo(photo_bytes, card, FakeModel(), cache_dir=tmp_path)
    model = FakeModel()
    second = check_photo(photo_bytes, card, model, cache_dir=tmp_path)
    assert model.calls == [] and second.cached and not first.cached
    assert second.rules == first.rules


def test_cache_misses_when_anything_changes(card, photo_bytes, tmp_path):
    check_photo(photo_bytes, card, FakeModel(), cache_dir=tmp_path)
    for options in ({"user_context": "live event"}, {"calls": "one"}):
        model = FakeModel()
        check_photo(photo_bytes, card, model, cache_dir=tmp_path, **options)
        assert model.calls, options
    other = FakeModel()
    other.model = "other"
    check_photo(photo_bytes, card, other, cache_dir=tmp_path)
    assert other.calls


def test_broken_cache_file_is_ignored(card, photo_bytes, tmp_path):
    check_photo(photo_bytes, card, FakeModel(), cache_dir=tmp_path)
    for f in tmp_path.iterdir():
        f.write_text("{broken")
    assert check_photo(photo_bytes, card, FakeModel(), cache_dir=tmp_path).cached is False


def test_parallel_photos_share_a_cache_safely(card, photo_bytes, tmp_path):
    threads = [
        threading.Thread(
            target=check_photo,
            args=(photo_bytes, card, FakeModel()),
            kwargs={"cache_dir": tmp_path},
        )
        for _ in range(4)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(list(tmp_path.glob("*.json"))) == 1 and not list(tmp_path.glob("*.tmp"))


def test_package_does_not_need_django():
    code = "import sys, alignlyphotos, alignlyphotos.cli; assert 'django' not in sys.modules"
    subprocess.run([sys.executable, "-c", code], check=True)
