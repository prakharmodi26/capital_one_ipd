"""Thin async client for the self-hosted vLLM Qwen endpoint (OpenAI-compatible).

Config comes from the environment only: QWEN_BASE_URL, QWEN_API_KEY, QWEN_MODEL.
Never logs prompts, images, keys or full model payloads.
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import time

from jsonschema import Draft202012Validator
from openai import APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI

MODEL = os.environ.get("QWEN_MODEL", "qwen3-vl-32b")
CONCURRENCY = 4

_client: AsyncOpenAI | None = None
# One limiter for the whole process so parallel jobs cannot exceed the agreed concurrency.
_limit: asyncio.Semaphore | None = None


def configured() -> bool:
    return bool(os.environ.get("QWEN_BASE_URL") and os.environ.get("QWEN_API_KEY"))


def _get_client() -> AsyncOpenAI:
    global _client, _limit
    if _client is None:
        if not configured():
            raise QwenError("config", "QWEN_BASE_URL and QWEN_API_KEY must be set")
        _client = AsyncOpenAI(base_url=os.environ["QWEN_BASE_URL"], api_key=os.environ["QWEN_API_KEY"],
                              timeout=240, max_retries=0)
        _limit = asyncio.Semaphore(CONCURRENCY)
    return _client


class QwenError(Exception):
    """Sanitized error: a short kind plus a message that never contains request payloads."""

    def __init__(self, kind: str, message: str):
        super().__init__(f"{kind}: {message}")
        self.kind = kind
        self.message = message


def _sanitize(exc: Exception) -> QwenError:
    if isinstance(exc, APIStatusError):
        detail = str(getattr(exc, "message", ""))[:300]
        return QwenError(f"http_{exc.status_code}", detail)
    if isinstance(exc, APITimeoutError):
        return QwenError("timeout", "model call timed out")
    if isinstance(exc, APIConnectionError):
        return QwenError("unreachable", "could not connect to the model endpoint")
    return QwenError(type(exc).__name__, "unexpected error")


def _retryable(err: QwenError) -> bool:
    return err.kind in ("timeout", "unreachable") or err.kind in ("http_500", "http_502", "http_503", "http_504", "http_429")


async def chat_json(system: str, user_content, schema: dict, *, name: str, max_tokens: int = 600,
                    logprobs: bool = False) -> dict:
    """One guided-JSON call. Returns {data, raw, latency_s, usage, finish_reason, logprob_tokens}.

    Raises QwenError on transport/HTTP failure, unparsable JSON or schema-invalid output.
    """
    Draft202012Validator.check_schema(schema)
    client = _get_client()
    extra = {"logprobs": True, "top_logprobs": 20} if logprobs else {}
    last: QwenError | None = None
    for attempt in range(2):
        try:
            async with _limit:
                started = time.monotonic()
                response = await client.chat.completions.create(
                    model=MODEL,
                    messages=[{"role": "system", "content": system}, {"role": "user", "content": user_content}],
                    response_format={"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": schema}},
                    temperature=0, max_tokens=max_tokens, **extra)
                latency = round(time.monotonic() - started, 2)
        except Exception as exc:  # noqa: BLE001 - converted to a payload-free error
            last = _sanitize(exc)
            if attempt == 0 and _retryable(last):
                await asyncio.sleep(2)
                continue
            raise last from None
        choice = response.choices[0]
        raw = choice.message.content or ""
        if choice.finish_reason == "length":
            raise QwenError("truncated", "model output hit max_tokens before the JSON was complete")
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            raise QwenError("bad_json", "model output was not valid JSON") from None
        errors = sorted(Draft202012Validator(schema).iter_errors(data), key=lambda e: list(e.absolute_path))
        if errors:
            raise QwenError("schema_invalid", f"{'/'.join(map(str, errors[0].absolute_path))}: {errors[0].message[:200]}")
        tokens = None
        if logprobs and choice.logprobs is not None and choice.logprobs.content:
            tokens = [{"token": t.token, "logprob": t.logprob,
                       "top": [{"token": a.token, "logprob": a.logprob} for a in (t.top_logprobs or [])]}
                      for t in choice.logprobs.content]
        return {"data": data, "raw": raw, "latency_s": latency, "finish_reason": choice.finish_reason,
                "usage": response.usage.model_dump() if response.usage else None, "logprob_tokens": tokens}
    raise last or QwenError("unknown", "no attempt succeeded")


def level_probabilities(tokens: list[dict] | None, key_marker: str | None, candidates: list[str]) -> dict | None:
    """Probability of the chosen enum value from the logprobs of its tokens.

    Finds the first `"level": "` after `key_marker` (e.g. a field id key) in the token text and walks the value tokens. At each
    position, alternatives that cannot still spell one of the candidate values are discarded and the remainder is
    renormalized (softmax over allowed tokens only). The chosen level's probability is the product over positions.
    `others` gives every other level seen as a fork with its own probability. A level is exact when the fork token
    leaves a single candidate (its remaining tokens are then forced). When the fork token is shared (for example
    "clearly" covers clearly_not and clearly_yes), the distinguishing next token is not in top_logprobs, because those
    are conditional on the chosen path; such levels get probability None (shown as n/a) plus the combined group mass.

    Returns None when the token stream cannot be aligned. Raw model probability, uncalibrated.
    """
    if not tokens:
        return None
    # Character offset where each token starts, to align raw text positions with tokens.
    starts, pos = [], 0
    for t in tokens:
        starts.append(pos)
        pos += len(t["token"])
    # The server may normalize whitespace in the returned content, so align on the token text, not `raw`.
    raw = "".join(t["token"] for t in tokens)
    key_offset = raw.find(key_marker, 0) if key_marker else 0
    if key_offset < 0:
        return None
    marker = raw.find('"level"', key_offset)
    if marker < 0:
        return None
    colon = raw.find(":", marker)
    quote = raw.find('"', colon)
    if colon < 0 or quote < 0:
        return None
    value_start = quote + 1
    chosen = next((c for c in candidates if raw.startswith(c + '"', value_start)), None)
    if chosen is None:
        return None
    index = next((i for i, s in enumerate(starts) if s >= value_start), None)
    if index is None or starts[index] != value_start:
        return None  # the value starts in the middle of a token; do not guess
    acc, prob, forks = "", 1.0, []
    while acc != chosen:
        token = tokens[index]
        allowed = [a for a in token["top"] if any(c.startswith(acc + a["token"]) for c in candidates)]
        if not any(a["token"] == token["token"] for a in allowed):
            allowed.append({"token": token["token"], "logprob": token["logprob"]})
        total = sum(math.exp(a["logprob"]) for a in allowed)
        step = math.exp(token["logprob"]) / total if total else 0.0
        for a in allowed:
            if a["token"] != token["token"] and total:
                members = sorted(c for c in candidates if c.startswith(acc + a["token"]))
                if chosen in members:  # a different split of the chosen value (e.g. "m" + "ostly"), not another level
                    continue
                mass = round(prob * math.exp(a["logprob"]) / total, 4)
                for level in members:
                    forks.append({"level": level, "probability": mass if len(members) == 1 else None,
                                  "group": members, "group_probability": mass})
        prob *= step
        acc += token["token"]
        index += 1
        if not chosen.startswith(acc):
            return None
    return {"level": chosen, "probability": round(prob, 4),
            "others": sorted(forks, key=lambda f: -f["group_probability"])[:8],
            "note": "model probability over allowed level tokens, uncalibrated"}
