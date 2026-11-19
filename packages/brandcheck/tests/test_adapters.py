from types import SimpleNamespace

import httpx
import pytest

anthropic = pytest.importorskip("anthropic")

from brandcheck import (  # noqa: E402  only when anthropic is installed
    AnthropicModel,
    ModelBudgetExceeded,
    ModelUnavailable,
    OpenAICompatibleModel,
    check_photo,
    model_from_env,
)
from brandcheck.adapters import _to_anthropic  # noqa: E402


class FakeClaudeClient:
    """Stands in for anthropic.Anthropic: answers the forced tool call from its schema."""

    def __init__(self, stop_reason="tool_use", error=None):
        self.stop_reason = stop_reason
        self.error = error
        self.calls = []
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        schema = kwargs["tools"][0]["input_schema"]
        name = kwargs["tools"][0]["name"]
        if name == "full_card":
            data = {
                "fields": {
                    i: {"score": "100", "evidence": "fine"}
                    for i in schema["properties"]["fields"]["required"]
                },
                "mood": {m: "present" for m in schema["properties"]["mood"]["required"]},
            }
        else:
            data = {
                "content_description": "A desk.",
                "vibe_and_mood": "Calm.",
                "sentiment": {"label": "positive", "analysis": "Bright."},
                "mood_words": ["calm", "bright", "warm"],
            }
        block = SimpleNamespace(type="tool_use", input=data)
        return SimpleNamespace(
            content=[block], stop_reason=self.stop_reason, model="claude-test", id="msg_1"
        )


def model(client):
    return AnthropicModel(api_key="k", model="claude-test", client=client)


def test_messages_are_converted():
    system, chat = _to_anthropic(
        [
            {"role": "system", "content": "be strict"},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "score this"},
                    {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,QUJD"}},
                ],
            },
        ]
    )
    assert system == "be strict"
    assert chat[0]["content"][1] == {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/jpeg", "data": "QUJD"},
    }


def test_check_photo_works_on_claude(card, photo_bytes):
    client = FakeClaudeClient()
    result = check_photo(photo_bytes, card, model(client))
    assert result["brand_score"]["score"] == 100
    assert all(a["confidence"] is None for a in result["answers"])  # no logprobs on Claude
    assert result["model"] == "claude-test"
    first = client.calls[0]
    assert first["tool_choice"] == {"type": "tool", "name": "full_card"}
    assert first["temperature"] == 0


def test_cut_off_reply():
    with pytest.raises(ModelBudgetExceeded):
        model(FakeClaudeClient(stop_reason="max_tokens")).complete(
            [{"role": "user", "content": "hi"}], {"type": "object"}, name="x"
        )


def test_errors_map_to_brandcheck_errors():
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    with pytest.raises(ModelUnavailable) as err:
        model(FakeClaudeClient(error=anthropic.APITimeoutError(request=request))).complete(
            [{"role": "user", "content": "hi"}], {"type": "object"}, name="x"
        )
    assert err.value.kind == "timeout"
    response = httpx.Response(529, request=request)
    status = anthropic.APIStatusError("overloaded", response=response, body=None)
    with pytest.raises(ModelUnavailable) as err:
        model(FakeClaudeClient(error=status)).complete(
            [{"role": "user", "content": "hi"}], {"type": "object"}, name="x"
        )
    assert (err.value.kind, err.value.status_code) == ("http", 529)


def test_not_configured_without_key():
    with pytest.raises(ModelUnavailable) as err:
        AnthropicModel(api_key="", model="").complete([], {})
    assert err.value.kind == "not_configured"


def test_pick_provider(monkeypatch):
    monkeypatch.setenv("VISION_MODEL_NAME", "m")
    assert isinstance(model_from_env(), OpenAICompatibleModel)
    monkeypatch.setenv("VISION_MODEL_PROVIDER", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    picked = model_from_env()
    assert isinstance(picked, AnthropicModel) and picked.api_key == "k"
    with pytest.raises(ValueError):
        model_from_env("gemini")
