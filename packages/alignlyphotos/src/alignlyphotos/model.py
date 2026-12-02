"""The model boundary. Everything else in alignlyphotos talks to a `VisionModel`, never to an SDK.

To use a different model, write a class with the same `complete` method and pass it in.
`OpenAICompatibleModel` works with any OpenAI-compatible server (vLLM serving Qwen, OpenAI, ...).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Protocol


class ModelUnavailable(Exception):
    """The call failed before a usable reply.

    `kind` is one of not_configured, connection, timeout, http, bad_finish or other.
    """

    def __init__(
        self, kind: str = "other", status_code: int | None = None, request_id: str = ""
    ) -> None:
        super().__init__(kind)
        self.kind = kind
        self.status_code = status_code
        self.request_id = request_id


class ModelBudgetExceeded(Exception):
    """The prompt does not fit the model, or the reply hit the output limit."""


@dataclass(frozen=True)
class ModelReply:
    content: str
    requested_model: str
    returned_model: str
    # With logprobs=True: one {"token", "logprob", "top": [{"token", "logprob"}]} per
    # output token. Kept raw for analysis; alignlyphotos does not use them.
    logprob_tokens: list[dict] | None = field(default=None, compare=False)
    finish_reason: str | None = field(default="stop", compare=False)
    request_id: str = field(default="", compare=False)
    # {"prompt_tokens": int, "output_tokens": int} when the server reports them.
    usage: dict | None = field(default=None, compare=False)


class VisionModel(Protocol):
    """Any model alignlyphotos can use. One guided-JSON chat call that returns a ModelReply."""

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
    ) -> ModelReply: ...


class OpenAICompatibleModel:
    """A vision model behind an OpenAI-compatible API (the team's Qwen3-VL server, for one)."""

    def __init__(self, *, base_url: str, api_key: str, model: str, timeout: float = 120.0) -> None:
        self.base_url = base_url
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    @classmethod
    def from_env(cls) -> OpenAICompatibleModel:
        """Read the same VISION_MODEL_* variables the backend uses."""
        return cls(
            base_url=os.environ.get("VISION_MODEL_BASE_URL", ""),
            api_key=os.environ.get("VISION_MODEL_API_KEY", ""),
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
        if not (self.base_url and self.api_key and self.model):
            raise ModelUnavailable("not_configured")
        # Imported here so the rest of the package (and the tests) work without a network setup.
        from openai import APIError, OpenAI

        client = OpenAI(
            base_url=self.base_url,
            api_key=self.api_key,
            timeout=timeout or self.timeout,
            max_retries=0,
        )
        try:
            reply = client.chat.completions.create(
                model=self.model,
                messages=messages,
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": name, "schema": schema},
                },
                temperature=0,
                max_tokens=max_tokens,
                **({"logprobs": True, "top_logprobs": 20} if logprobs else {}),
            )
        except APIError as exc:
            raise _classify(exc) from None
        finally:
            client.close()
        choice = reply.choices[0] if reply.choices else None
        finish_reason = choice.finish_reason if choice else None
        request_id = _request_id(reply)
        if finish_reason != "stop" and require_stop:
            if finish_reason == "length":
                raise ModelBudgetExceeded
            raise ModelUnavailable("bad_finish", request_id=request_id)
        return ModelReply(
            (choice.message.content if choice else None) or "",
            self.model,
            reply.model,
            _logprob_tokens(choice) if logprobs and choice else None,
            finish_reason,
            request_id,
            _usage(reply.usage),
        )


def _usage(usage) -> dict | None:
    if usage is None:
        return None
    return {"prompt_tokens": usage.prompt_tokens, "output_tokens": usage.completion_tokens}


def _classify(exc) -> ModelUnavailable | ModelBudgetExceeded:
    from openai import APIConnectionError, APIStatusError, APITimeoutError

    request_id = getattr(exc, "request_id", None)
    request_id = request_id if isinstance(request_id, str) else ""
    if isinstance(exc, APITimeoutError):
        return ModelUnavailable("timeout", request_id=request_id)
    if isinstance(exc, APIConnectionError):
        return ModelUnavailable("connection", request_id=request_id)
    if isinstance(exc, APIStatusError):
        too_long = exc.status_code == 400 and any(
            phrase in exc.message.lower()
            for phrase in ("context length", "maximum model length", "max_model_len")
        )
        if too_long:
            return ModelBudgetExceeded()
        return ModelUnavailable("http", exc.status_code, request_id)
    return ModelUnavailable("other", request_id=request_id)


def _request_id(reply) -> str:
    for candidate in (getattr(reply, "_request_id", None), getattr(reply, "id", None)):
        if isinstance(candidate, str) and candidate:
            return candidate
    return ""


def _logprob_tokens(choice) -> list[dict] | None:
    content = getattr(choice.logprobs, "content", None) if choice.logprobs else None
    if not content:
        return None
    return [
        {
            "token": t.token,
            "logprob": t.logprob,
            "top": [{"token": a.token, "logprob": a.logprob} for a in (t.top_logprobs or [])],
        }
        for t in content
    ]
