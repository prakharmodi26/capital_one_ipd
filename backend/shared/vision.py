"""Provider-neutral model boundary. Credentials and SDK objects stay here."""

import logging
from dataclasses import dataclass
from typing import Protocol

from django.conf import settings
from openai import APIError, APIStatusError, OpenAI

logger = logging.getLogger(__name__)


class ModelUnavailable(Exception):
    pass


class ModelBudgetExceeded(Exception):
    pass


@dataclass(frozen=True)
class ModelReply:
    content: str
    requested_model: str
    returned_model: str


class VisionAdapter(Protocol):
    def complete(
        self,
        messages: list[dict],
        schema: dict,
        *,
        name: str = "test_v0",
        max_tokens: int = 2048,
        timeout: float | None = None,
    ) -> ModelReply: ...


class QwenAdapter:
    def complete(
        self,
        messages: list[dict],
        schema: dict,
        *,
        name: str = "test_v0",
        max_tokens: int = 2048,
        timeout: float | None = None,
    ) -> ModelReply:
        """One guided-JSON call. `timeout` defaults to QWEN_TIMEOUT_SECONDS.

        Background jobs such as answer-card generation pass a longer timeout and a
        larger `max_tokens`. Request-time callers keep the defaults.
        """
        if not (
            settings.QWEN_BASE_URL
            and settings.QWEN_API_KEY.get_secret_value()
            and settings.QWEN_MODEL
        ):
            logger.warning("Model call failed", extra={"model_failure": "not_configured"})
            raise ModelUnavailable from None
        try:
            with OpenAI(
                base_url=settings.QWEN_BASE_URL,
                api_key=settings.QWEN_API_KEY.get_secret_value(),
                timeout=timeout or settings.QWEN_TIMEOUT_SECONDS,
                max_retries=0,
            ) as client:
                reply = client.chat.completions.create(
                    model=settings.QWEN_MODEL,
                    messages=messages,
                    response_format={
                        "type": "json_schema",
                        "json_schema": {"name": name, "schema": schema},
                    },
                    temperature=0,
                    max_tokens=max_tokens,
                )
        except APIError as exc:
            status_code = exc.status_code if isinstance(exc, APIStatusError) else None
            too_long = status_code == 400 and any(
                phrase in exc.message.lower()
                for phrase in ("context length", "maximum model length", "max_model_len")
            )
            logger.warning(
                "Model call failed",
                extra={
                    "model_failure": "context_length" if too_long else "api_error",
                    "error_class": type(exc).__name__,
                    "status_code": status_code,
                },
            )
            raise (ModelBudgetExceeded if too_long else ModelUnavailable) from None
        finish_reason = reply.choices[0].finish_reason if reply.choices else None
        if finish_reason != "stop":
            logger.warning(
                "Model call failed",
                extra={"model_failure": "incomplete_reply", "finish_reason": finish_reason},
            )
            raise (ModelBudgetExceeded if finish_reason == "length" else ModelUnavailable) from None
        return ModelReply(reply.choices[0].message.content or "", settings.QWEN_MODEL, reply.model)
