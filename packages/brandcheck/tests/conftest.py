"""A fake model, so the tests run with no network, no API key and no Django."""

import base64
import io
import json
import math
import threading
from pathlib import Path

import pytest
from PIL import Image

from brandcheck.model import ModelReply

FIXTURES = Path(__file__).parent / "fixtures"


class FakeModel:
    """Answers each kind of call with fixed JSON and records what it was asked.

    `scores` maps a criterion id to its answer ("100", "75", ..., "cannot_assess"); any
    criterion not listed gets "100". `confidence` is the probability given to every score.
    `card_replies` is a list of compile replies, one per attempt.
    """

    def __init__(self, scores=None, confidence=0.9, card_replies=None, finish_reason="stop"):
        self.scores = scores or {}
        self.confidence = confidence
        self.card_replies = list(card_replies or [])
        self.finish_reason = finish_reason
        self.calls = []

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
        self.calls.append(
            {
                "name": name,
                "messages": messages,
                "schema": schema,
                "max_tokens": max_tokens,
                "logprobs": logprobs,
            }
        )
        if name == "answer_card":
            content = self.card_replies.pop(0)
            if not isinstance(content, str):
                content = json.dumps(content)
        elif name == "full_card":
            fields = schema["properties"]["fields"]["required"]
            moods = schema["properties"]["mood"]["required"]
            content = json.dumps(
                {
                    "fields": {
                        i: {"score": self.scores.get(i, "100"), "evidence": "Seen in the photo."}
                        for i in fields
                    },
                    "mood": {m: "present" for m in moods},
                }
            )
        elif name == "photo_summary":
            data = {
                "content_description": "A person at a desk by a window.",
                "vibe_and_mood": "Calm and bright.",
                "sentiment": {"label": "positive", "analysis": "Warm daylight."},
                "mood_words": ["calm", "bright", "focused"],
            }
            if "response_to_user" in schema["properties"]:
                data["response_to_user"] = "You said this is a live event."
            content = json.dumps(data)
        else:
            raise AssertionError(f"unexpected call {name}")
        tokens = self._tokens(content) if logprobs else None
        return ModelReply(content, "fake", "fake-1", tokens, self.finish_reason)

    def _tokens(self, content):
        """One token per character. The first character of every score value carries the
        confidence, with the rest of the probability on a different score."""
        tokens = [
            {"token": ch, "logprob": 0.0, "top": [{"token": ch, "logprob": 0.0}]} for ch in content
        ]
        marker = '"score": "'
        start = content.find(marker)
        while start >= 0:
            i = start + len(marker)
            ch = content[i]
            other = "5" if ch != "5" else "1"
            tokens[i] = {
                "token": ch,
                "logprob": math.log(self.confidence),
                "top": [
                    {"token": ch, "logprob": math.log(self.confidence)},
                    {"token": other, "logprob": math.log(1 - self.confidence)},
                ],
            }
            start = content.find(marker, i)
        return tokens


@pytest.fixture
def card():
    return json.loads((FIXTURES / "card.json").read_text(encoding="utf-8"))


@pytest.fixture
def photo_bytes():
    buffer = io.BytesIO()
    Image.new("RGB", (2000, 1000), "skyblue").save(buffer, format="JPEG")
    return buffer.getvalue()


class FlakyModel(FakeModel):
    """A FakeModel that fails first. `failures` is a list, one item per call, of an exception
    to raise or "bad_json" to reply with broken JSON. After the list runs out, calls work."""

    def __init__(self, failures, **kwargs):
        super().__init__(**kwargs)
        self.failures = list(failures)

    def complete(self, messages, schema, **kwargs):
        if self.failures:
            failure = self.failures.pop(0)
            self.calls.append({"name": kwargs.get("name"), "failed": True})
            if failure == "bad_json":
                return ModelReply("{not json", "fake", "fake-1", None, "stop")
            if failure == "cut_off":
                return ModelReply('{"fields": {', "fake", "fake-1", None, "length")
            raise failure
        return super().complete(messages, schema, **kwargs)


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    """Retries wait a few seconds in real use. Not in tests."""
    monkeypatch.setattr("brandcheck.check._sleep", lambda seconds: None)


@pytest.fixture
def photo_folder(tmp_path, photo_bytes):
    """Three photos (one dark, so it can score differently) and a file that is not a photo."""
    folder = tmp_path / "photos"
    folder.mkdir()
    (folder / "a_good.jpg").write_bytes(photo_bytes)
    buffer = io.BytesIO()
    Image.new("RGB", (800, 600), "black").save(buffer, format="PNG")
    (folder / "b_dark.png").write_bytes(buffer.getvalue())
    (folder / "c_other.JPEG").write_bytes(photo_bytes)
    (folder / "notes.txt").write_text("not a photo")
    return folder


class ScoreByPhotoModel(FakeModel):
    """Gives a lower score to dark photos, so batch results differ per photo."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._lock = threading.Lock()  # photos are scored in parallel

    def complete(self, messages, schema, **kwargs):
        with self._lock:
            if kwargs.get("name") == "full_card":
                url = messages[1]["content"][1]["image_url"]["url"]
                image = Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1])))
                dark = image.convert("L").resize((1, 1)).getpixel((0, 0)) < 40
                self.scores = {"clear_focal_point": "25"} if dark else {}
            return super().complete(messages, schema, **kwargs)
