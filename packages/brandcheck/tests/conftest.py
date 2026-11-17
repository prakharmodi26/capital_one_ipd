"""A fake model, so the tests run with no network, no API key and no Django."""

import io
import json
import math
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

    def complete(self, messages, schema, *, name="", max_tokens=2048, timeout=None,
                 logprobs=False, require_stop=True):
        self.calls.append({"name": name, "messages": messages, "schema": schema,
                           "max_tokens": max_tokens, "logprobs": logprobs})
        if name == "answer_card":
            content = self.card_replies.pop(0)
            if not isinstance(content, str):
                content = json.dumps(content)
        elif name == "full_card":
            fields = schema["properties"]["fields"]["required"]
            moods = schema["properties"]["mood"]["required"]
            content = json.dumps({
                "fields": {
                    i: {"score": self.scores.get(i, "100"), "evidence": "Seen in the photo."}
                    for i in fields
                },
                "mood": {m: "present" for m in moods},
            })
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
        tokens = [{"token": ch, "logprob": 0.0, "top": [{"token": ch, "logprob": 0.0}]}
                  for ch in content]
        marker = '"score": "'
        start = content.find(marker)
        while start >= 0:
            i = start + len(marker)
            ch = content[i]
            other = "5" if ch != "5" else "1"
            tokens[i] = {
                "token": ch,
                "logprob": math.log(self.confidence),
                "top": [{"token": ch, "logprob": math.log(self.confidence)},
                        {"token": other, "logprob": math.log(1 - self.confidence)}],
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