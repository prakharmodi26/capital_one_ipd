"""Ready-made models besides OpenAICompatibleModel, and picking one from the environment.

AnthropicModel runs alignlyphotos on Claude. Install it with `pip install alignlyPhotos[anthropic]`.
Claude does not return token log-probabilities.
"""

from __future__ import annotations

import json
import os

from alignlyphotos.model import (
    ModelBudgetExceeded,
    ModelReply,
    ModelUnavailable,
    OpenAICompatibleModel,
)

PROVIDERS = ("openai", "anthropic")


class AnthropicModel:
    """Claude through the Anthropic API. The JSON shape is enforced by asking Claude to call
    one tool whose input schema is the schema alignlyphotos wants."""

    def __init__(self, *, api_key: str, model: str, timeout: float = 120.0, client=None):
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self._client = client  # for tests; normally made on each call

    @classmethod
    def from_env(cls) -> AnthropicModel:
        return cls(
            api_key=os.environ.get("ANTHROPIC_API_KEY")
            or os.environ.get("VISION_MODEL_API_KEY", ""),
            model=os.environ.get("VISION_MODEL_NAME", ""),
            timeout=float(os.environ.get("VISION_MODEL_TIMEOUT_SECONDS", "120")),
        )

    def complete(
        self,
        messages: list[dict],
        schema: dict,
        *,
        name: str = "alignlyphotos",
        max_tokens: int = 2048,
        timeout: float | None = None,
        logprobs: bool = False,
        require_stop: bool = True,
    ) -> ModelReply:
        if not (self.api_key and self.model):
            raise ModelUnavailable("not_configured")
        try:
            import anthropic
        except ImportError:
            raise ModelUnavailable("not_configured") from None

        client = self._client or anthropic.Anthropic(
            api_key=self.api_key, timeout=timeout or self.timeout, max_retries=0
        )
        system, chat = _to_anthropic(messages)
        tool_name = (name or "answer")[:64]
        try:
            reply = client.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                temperature=0,
                system=system,
                messages=chat,
                tools=[
                    {
                        "name": tool_name,
                        "description": "Give the answer. Fill every field the schema asks for.",
                        "input_schema": schema,
                    }
                ],
                tool_choice={"type": "tool", "name": tool_name},
            )
        except anthropic.APITimeoutError:
            raise ModelUnavailable("timeout") from None
        except anthropic.APIConnectionError:
            raise ModelUnavailable("connection") from None
        except anthropic.APIStatusError as exc:
            if exc.status_code == 400 and "too long" in str(exc).lower():
                raise ModelBudgetExceeded from None
            raise ModelUnavailable("http", exc.status_code) from None

        if reply.stop_reason == "max_tokens" and require_stop:
            raise ModelBudgetExceeded
        block = next((b for b in reply.content if getattr(b, "type", "") == "tool_use"), None)
        if block is None:
            raise ModelUnavailable("bad_finish", request_id=getattr(reply, "id", "") or "")
        usage = getattr(reply, "usage", None)
        return ModelReply(
            json.dumps(block.input),
            self.model,
            getattr(reply, "model", self.model) or self.model,
            None,
            "length" if reply.stop_reason == "max_tokens" else "stop",
            getattr(reply, "id", "") or "",
            None
            if usage is None
            else {"prompt_tokens": usage.input_tokens, "output_tokens": usage.output_tokens},
        )


def _to_anthropic(messages: list[dict]) -> tuple[str, list[dict]]:
    """OpenAI-style messages to Anthropic's: the system text apart, image data URLs as
    base64 image blocks."""
    system = []
    chat = []
    for m in messages:
        if m["role"] == "system":
            system.append(m["content"] if isinstance(m["content"], str) else str(m["content"]))
            continue
        content = m["content"]
        if isinstance(content, str):
            blocks = [{"type": "text", "text": content}]
        else:
            blocks = []
            for part in content:
                if part.get("type") == "text":
                    blocks.append({"type": "text", "text": part["text"]})
                elif part.get("type") == "image_url":
                    url = part["image_url"]["url"]
                    header, data = url.split(",", 1)
                    media_type = header.removeprefix("data:").split(";")[0]
                    blocks.append(
                        {
                            "type": "image",
                            "source": {"type": "base64", "media_type": media_type, "data": data},
                        }
                    )
        chat.append({"role": m["role"], "content": blocks})
    return "\n\n".join(system), chat


def model_from_env(provider: str | None = None):
    """The model named by `provider` or VISION_MODEL_PROVIDER: openai (any OpenAI-compatible
    server, the default) or anthropic."""
    provider = (provider or os.environ.get("VISION_MODEL_PROVIDER") or "openai").lower()
    if provider == "openai":
        return OpenAICompatibleModel.from_env()
    if provider == "anthropic":
        return AnthropicModel.from_env()
    raise ValueError(f"unknown provider '{provider}', use one of: {', '.join(PROVIDERS)}")
