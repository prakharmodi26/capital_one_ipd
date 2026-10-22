"""Provider-neutral model boundary. Credentials and SDK objects stay here."""

import json
from dataclasses import dataclass
from typing import Protocol

from django.conf import settings
from openai import APIError, OpenAI


class ModelUnavailable(Exception):
    pass


@dataclass(frozen=True)
class ModelReply:
    content: str
    requested_model: str
    returned_model: str


class VisionAdapter(Protocol):
    def complete(self, messages: list[dict], schema: dict) -> ModelReply: ...


class QwenAdapter:
    def complete(self, messages: list[dict], schema: dict) -> ModelReply:
        if not (
            settings.QWEN_BASE_URL
            and settings.QWEN_API_KEY.get_secret_value()
            and settings.QWEN_MODEL
        ):
            raise ModelUnavailable from None
        response_format = (
            {"type": "json_schema", "json_schema": {"name": "test_v0", "schema": schema}}
            if settings.QWEN_JSON_SCHEMA
            else {"type": "json_object"}
        )
        if not settings.QWEN_JSON_SCHEMA:
            messages = [
                {
                    "role": "system",
                    "content": "Return JSON matching this schema: " + json.dumps(schema),
                },
                *messages,
            ]
        try:
            with OpenAI(
                base_url=settings.QWEN_BASE_URL,
                api_key=settings.QWEN_API_KEY.get_secret_value(),
                timeout=settings.QWEN_TIMEOUT_SECONDS,
                max_retries=0,
            ) as client:
                reply = client.chat.completions.create(
                    model=settings.QWEN_MODEL,
                    messages=messages,
                    response_format=response_format,
                    temperature=0,
                    max_tokens=2048,
                )
        except APIError:
            raise ModelUnavailable from None
        if not reply.choices or reply.choices[0].finish_reason != "stop":
            raise ModelUnavailable from None
        return ModelReply(reply.choices[0].message.content or "", settings.QWEN_MODEL, reply.model)
