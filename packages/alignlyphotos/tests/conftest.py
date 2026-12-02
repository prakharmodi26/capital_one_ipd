"""A fake model, so the tests run with no network, no API key and no Django."""

import base64
import io
import json
import threading

import pytest
from PIL import Image

from alignlyphotos import Card, Rule
from alignlyphotos.model import ModelReply

KIND = "lifestyle photos of people"
CARD_FILE = """
from alignlyphotos import Card, Rule

card = Card(
    name="Test brand",
    rules=[
        Rule(
            name="Bright, natural light",
            meets=["The scene is bright and evenly lit, like daylight."],
            misses=["Shadows across faces are dark and hard-edged."],
        ),
    ],
)
"""


def make_card() -> Card:
    """The same three rules as the backend's tests/card_helpers.py SAMPLE_CARD."""
    return Card(
        name="Test brand",
        rules=[
            Rule(
                name="Bright, natural light",
                applies_to="every photo",
                meets=["The scene is bright and evenly lit, like daylight."],
                misses=["Shadows across faces are dark and hard-edged."],
                mixed=["The light is mostly natural, but a small area has hard shadows."],
                not_a_fault=["Soft, gradual shadows that give faces shape are fine."],
            ),
            Rule(
                name="Real, unposed moments",
                applies_to=KIND,
                meets=["People are caught in the middle of a real activity."],
                misses=[
                    "People have stopped what they are doing to pose for the camera.",
                    "Someone staring at a phone screen is the main action of the photo.",
                ],
            ),
            Rule(
                name="No illustration on the photo",
                meets=["The photo has no drawn illustration on it."],
                misses=["Drawn shapes or icons sit on top of the photo."],
            ),
        ],
    )


class FakeModel:
    """Answers every call from its schema and records what it was asked.

    `levels` maps a rule id to its level (default meets). `kinds` maps a kind of photo to
    yes or no (default yes). Every reply reports 100 prompt and 20 output tokens.
    """

    model = "fake"

    def __init__(self, levels=None, kinds=None, finish_reason="stop"):
        self.levels = levels or {}
        self.kinds = kinds or {}
        self.finish_reason = finish_reason
        self.calls = []
        self.lock = threading.Lock()

    def complete(
        self,
        messages,
        schema,
        *,
        name="",
        max_tokens=2048,
        timeout=None,
        logprobs=False,
        require_stop=True,
    ):
        with self.lock:
            self.calls.append(
                {"name": name, "messages": messages, "schema": schema, "max_tokens": max_tokens}
            )
        keys = list(schema["properties"])
        if name == "picture_kinds":
            data = {k: self.kinds.get(k, "yes") for k in keys}
        elif name == "rule_answers":
            data = {
                i: {"justification": f"Seen for {i}.", "level": self.levels.get(i, "meets")}
                for i in keys
            }
        else:
            raise AssertionError(f"unexpected call {name}")
        usage = {"prompt_tokens": 100, "output_tokens": 20}
        return ModelReply(json.dumps(data), "fake", "fake-1", None, self.finish_reason, "", usage)

    def rule_calls(self):
        return [c for c in self.calls if c["name"] == "rule_answers"]


class FlakyModel(FakeModel):
    """A FakeModel that fails first. `failures` is a list, one item per call, of an exception
    to raise, "bad_json" (broken JSON) or "cut_off" (stopped at the output limit)."""

    def __init__(self, failures, **kwargs):
        super().__init__(**kwargs)
        self.failures = list(failures)

    def complete(self, messages, schema, **kwargs):
        with self.lock:
            failure = self.failures.pop(0) if self.failures else None
            if failure is not None:
                self.calls.append({"name": kwargs.get("name"), "failed": True})
        if failure == "bad_json":
            return ModelReply("{not json", "fake", "fake-1", None, "stop")
        if failure == "cut_off":
            return ModelReply('{"x": {', "fake", "fake-1", None, "length")
        if failure is not None:
            raise failure
        return super().complete(messages, schema, **kwargs)


class ScoreByPhotoModel(FakeModel):
    """Dark photos miss "Bright, natural light", so batch results differ per photo."""

    def complete(self, messages, schema, **kwargs):
        url = messages[1]["content"][1]["image_url"]["url"]
        image = Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1])))
        dark = image.convert("L").resize((1, 1)).getpixel((0, 0)) < 40
        if dark and "bright_natural_light" in schema["properties"]:
            data = {
                i: {
                    "justification": "The photo is almost black.",
                    "level": "misses" if i == "bright_natural_light" else "meets",
                }
                for i in schema["properties"]
            }
            usage = {"prompt_tokens": 100, "output_tokens": 20}
            with self.lock:
                self.calls.append({"name": kwargs.get("name"), "schema": schema})
            return ModelReply(json.dumps(data), "fake", "fake-1", None, "stop", "", usage)
        return super().complete(messages, schema, **kwargs)


@pytest.fixture
def card():
    return make_card()


@pytest.fixture
def card_file(tmp_path):
    path = tmp_path / "card.py"
    path.write_text(CARD_FILE)
    return path


@pytest.fixture
def full_card_file(tmp_path):
    """A card file holding make_card()'s three rules."""
    path = tmp_path / "brand.py"
    path.write_text("from conftest import make_card\n\ncard = make_card()\n")
    return path


@pytest.fixture
def photo_bytes():
    buffer = io.BytesIO()
    Image.new("RGB", (2000, 1000), "skyblue").save(buffer, format="JPEG")
    return buffer.getvalue()


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    """Retries wait a few seconds in real use. Not in tests."""
    monkeypatch.setattr("alignlyphotos.check._sleep", lambda seconds: None)


@pytest.fixture
def photo_folder(tmp_path, photo_bytes):
    """Three photos (one dark, so it can be judged differently) and a file that is not a
    photo."""
    folder = tmp_path / "photos"
    folder.mkdir()
    (folder / "a_good.jpg").write_bytes(photo_bytes)
    buffer = io.BytesIO()
    Image.new("RGB", (800, 600), "black").save(buffer, format="PNG")
    (folder / "b_dark.png").write_bytes(buffer.getvalue())
    (folder / "c_other.JPEG").write_bytes(photo_bytes)
    (folder / "notes.txt").write_text("not a photo")
    return folder
