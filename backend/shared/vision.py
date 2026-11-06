"""Provider-neutral model boundary. Credentials and SDK objects stay here."""

import logging
from dataclasses import dataclass, field
from typing import Protocol

from django.conf import settings
from openai import APIConnectionError, APIError, APIStatusError, APITimeoutError, OpenAI

from shared.model_cap import CallOrigin, NoFreeSlot, model_slot

logger = logging.getLogger(__name__)


class ModelUnavailable(Exception):
    """The call failed before a usable reply. Carries no payload, so it is safe to log.

    `kind` is one of not_configured, connection, timeout, http or bad_finish.
    """

    def __init__(
        self, kind: str = "other", status_code: int | None = None, request_id: str = ""
    ) -> None:
        super().__init__(kind)
        self.kind = kind
        self.status_code = status_code
        self.request_id = request_id

    @property
    def outage(self) -> bool:
        """The model looks down (cannot connect, times out or answers 5xx), not just busy."""
        return self.kind in ("connection", "timeout") or (
            self.kind == "http" and (self.status_code or 0) >= 500
        )


class ModelBusy(ModelUnavailable):
    """Every model-call slot stayed taken for the whole wait (`shared/model_cap.py`).

    The model itself is fine, so this is not an outage; it is `model_busy` to a worker and
    `503 MODEL_BUSY` to the guideline test.
    """

    def __init__(self) -> None:
        super().__init__("busy")


class ModelBudgetExceeded(Exception):
    """The prompt does not fit the model, or the reply hit the output limit."""


@dataclass(frozen=True)
class ModelReply:
    content: str
    requested_model: str
    returned_model: str
    # With logprobs=True: one {"token", "logprob", "top": [{"token", "logprob"}]} per
    # output token. Used to read how sure the model was of a score (card analysis).
    logprob_tokens: list[dict] | None = field(default=None, compare=False)
    finish_reason: str | None = field(default="stop", compare=False)
    request_id: str = field(default="", compare=False)


class VisionAdapter(Protocol):
    def complete(
        self,
        messages: list[dict],
        schema: dict,
        *,
        name: str = "test_v0",
        max_tokens: int = 2048,
        timeout: float | None = None,
        logprobs: bool = False,
        require_stop: bool = True,
    ) -> ModelReply: ...


class QwenAdapter:
    """The OpenAI-compatible vision model. `origin` is who is calling, which decides how the
    shared cap on concurrent model calls treats it (only batch calls give way to the live
    reserve)."""

    def __init__(self, origin: CallOrigin = CallOrigin.LIVE) -> None:
        self.origin = origin

    def complete(
        self,
        messages: list[dict],
        schema: dict,
        *,
        name: str = "test_v0",
        max_tokens: int = 2048,
        timeout: float | None = None,
        logprobs: bool = False,
        require_stop: bool = True,
    ) -> ModelReply:
        """One guided-JSON call. `timeout` defaults to VISION_MODEL_TIMEOUT_SECONDS.

        Background jobs such as answer-card generation pass a longer timeout and a
        larger `max_tokens`. Request-time callers keep the defaults. With
        `require_stop=False` a reply that ended for any reason other than a normal stop
        is returned with its `finish_reason`, so the worker can keep the raw reply and
        check it itself.
        """
        if not (
            settings.VISION_MODEL_BASE_URL
            and settings.VISION_MODEL_API_KEY.get_secret_value()
            and settings.VISION_MODEL_NAME
        ):
            logger.warning("Model call failed", extra={"model_failure": "not_configured"})
            raise ModelUnavailable("not_configured") from None
        try:
            call_timeout = timeout or settings.VISION_MODEL_TIMEOUT_SECONDS
            with _client(call_timeout) as client:
                # The slot is held for the HTTP call only, not for checking the reply.
                with model_slot(self.origin, timeout=call_timeout):
                    reply = client.chat.completions.create(
                        model=settings.VISION_MODEL_NAME,
                        messages=messages,
                        response_format={
                            "type": "json_schema",
                            "json_schema": {"name": name, "schema": schema},
                        },
                        temperature=0,
                        max_tokens=max_tokens,
                        **({"logprobs": True, "top_logprobs": 20} if logprobs else {}),
                    )
        except NoFreeSlot:
            logger.warning(
                "Model call failed",
                extra={"model_failure": "busy", "origin": self.origin.value},
            )
            raise ModelBusy from None
        except APIError as exc:
            failure = _classify(exc)
            if isinstance(failure, ModelBudgetExceeded):
                logger.warning(
                    "Model call failed",
                    extra={
                        "model_failure": "context_length",
                        "error_class": type(exc).__name__,
                        "status_code": getattr(exc, "status_code", None),
                    },
                )
            else:
                logger.warning(
                    "Model call failed",
                    extra={
                        "model_failure": "api_error",
                        "error_class": type(exc).__name__,
                        "status_code": failure.status_code,
                    },
                )
            raise failure from None
        choice = reply.choices[0] if reply.choices else None
        finish_reason = choice.finish_reason if choice else None
        request_id = _request_id(reply)
        if finish_reason != "stop" and require_stop:
            logger.warning(
                "Model call failed",
                extra={"model_failure": "incomplete_reply", "finish_reason": finish_reason},
            )
            if finish_reason == "length":
                raise ModelBudgetExceeded from None
            raise ModelUnavailable("bad_finish", request_id=request_id) from None
        return ModelReply(
            (choice.message.content if choice else None) or "",
            settings.VISION_MODEL_NAME,
            reply.model,
            _logprob_tokens(choice) if logprobs and choice else None,
            finish_reason,
            request_id,
        )


def model_answers(*, timeout: float = 5.0) -> bool:
    """Ask the model's /models endpoint whether the server is back.

    Any HTTP answer below 500 means the server is up (a refused key still counts as an
    answer). Cannot connect, a timeout or a 5xx means it is still down.
    """
    if not (settings.VISION_MODEL_BASE_URL and settings.VISION_MODEL_API_KEY.get_secret_value()):
        return False
    try:
        with _client(timeout) as client:
            client.models.list()
    except APIStatusError as exc:
        return exc.status_code < 500
    except APIError:
        return False
    return True


def _client(timeout: float) -> OpenAI:
    return OpenAI(
        base_url=settings.VISION_MODEL_BASE_URL,
        api_key=settings.VISION_MODEL_API_KEY.get_secret_value(),
        timeout=timeout,
        max_retries=0,
    )


def _classify(exc: APIError) -> ModelUnavailable | ModelBudgetExceeded:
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
    """The server's id for this call: the response header when the SDK saw one (OpenAI),
    otherwise the completion id in the body (vLLM)."""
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
