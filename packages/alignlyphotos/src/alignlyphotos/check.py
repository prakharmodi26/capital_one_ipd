"""Check one photo against a card: every call at once, each answer put back under its rule.

By default each rule gets its own model call, plus one picture-kind call when a rule applies
only to some kinds of photo. `calls="one"` puts every rule in one call, and a list of lists of
rule names packs them as given. The result has the same shape whatever the packing.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

from alignlyphotos import images, scorer
from alignlyphotos.card import Card, InvalidCard
from alignlyphotos.model import ModelReply, ModelUnavailable, VisionModel

DEFAULT_RETRIES = 2
DEFAULT_MAX_OUTPUT_TOKENS = 8192
RETRY_WAIT_SECONDS = (2, 5, 10)  # wait before retry 1, 2, 3 (and 10s after that)
_sleep = time.sleep  # replaced in tests


@dataclass(frozen=True)
class RuleResult:
    """How the photo did on one rule. `level` is meets, mixed or misses, or cannot_assess or
    not_applicable. `decided_by` is "model", or "picture_kind_check" when that check found the
    photo is not the rule's kind (then `justification` is None)."""

    name: str
    level: str
    justification: str | None
    applies_to: str | None
    decided_by: str


@dataclass(frozen=True)
class CallInfo:
    """One model call: the rules it carried (none for the picture-kind check), how long it
    took, how many tries it needed and the tokens the server reported (None when it did not)."""

    rules: tuple[str, ...]
    seconds: float
    tries: int
    prompt_tokens: int | None
    output_tokens: int | None


@dataclass(frozen=True)
class PhotoResult:
    """Every rule's answer for one photo, in card order, and what produced them."""

    rules: tuple[RuleResult, ...]
    card: str
    card_fingerprint: str
    prompt_version: str
    model: str
    picture_kinds: dict[str, str] | None  # the picture-kind check's answers, None when not run
    calls: tuple[CallInfo, ...]
    seconds: float  # wall time for the whole photo
    prompt_tokens: int | None
    output_tokens: int | None
    cached: bool = False

    def rule(self, name: str) -> RuleResult:
        return next(r for r in self.rules if r.name == name)

    def count(self, level: str) -> int:
        return sum(r.level == level for r in self.rules)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> PhotoResult:
        return cls(
            **{
                **data,
                "rules": tuple(RuleResult(**r) for r in data["rules"]),
                "calls": tuple(
                    CallInfo(**{**c, "rules": tuple(c["rules"])}) for c in data["calls"]
                ),
            }
        )


def is_retryable(exc: Exception) -> bool:
    """True for problems that often go away on a second try: a timeout, a dropped connection,
    a busy or broken server (429, 5xx), or a reply that was not valid JSON or broke its shape.
    Missing settings, a wrong key, a bad image or a reply cut off at the output limit fail the
    same way every time."""
    if isinstance(exc, scorer.AnswerCutOff):
        return False
    if isinstance(exc, scorer.AnswerFailed):
        return True
    if isinstance(exc, ModelUnavailable):
        if exc.kind == "http":
            return exc.status_code is None or exc.status_code == 429 or exc.status_code >= 500
        return exc.kind != "not_configured"
    return False


def call_groups(card: Card, calls) -> list[list[str]]:
    """The rule ids of each call. `calls` is "per_rule", "one", or a list of lists of rule
    names; a rule left out of the lists gets a call of its own."""
    ids = card.ids_by_name()
    if calls == "per_rule":
        return [[i] for i in ids.values()]
    if calls == "one":
        return [list(ids.values())]
    if isinstance(calls, str) or not all(
        isinstance(g, (list, tuple)) and g and all(isinstance(n, str) for n in g)
        for g in calls or [None]
    ):
        raise InvalidCard(['calls must be "per_rule", "one" or a list of lists of rule names'])
    named = [name for group in calls for name in group]
    unknown = [name for name in named if name not in ids]
    repeated = sorted({name for name in named if named.count(name) > 1})
    if unknown or repeated:
        raise InvalidCard(
            [f"calls names no rule '{n}'" for n in unknown]
            + [f"calls names '{n}' more than once" for n in repeated]
        )
    left = [[ids[r.name]] for r in card.rules if r.name not in named]
    return [[ids[name] for name in group] for group in calls] + left


def _send(request: scorer.CallRequest, model: VisionModel, retries: int):
    """One call, tried again while it fails in a way that can go away.
    Returns (checked reply, last ModelReply, tries, seconds)."""
    started = time.monotonic()
    for attempt in range(retries + 1):
        try:
            reply: ModelReply = model.complete(
                request.messages,
                request.schema,
                name=request.schema_name,
                max_tokens=request.max_tokens,
                logprobs=request.logprobs,
                require_stop=False,
            )
            data = scorer.read_reply(request, reply.content, reply.finish_reason)
            return data, reply, attempt + 1, time.monotonic() - started
        except Exception as exc:
            if attempt == retries or not is_retryable(exc):
                raise
            _sleep(RETRY_WAIT_SECONDS[min(attempt, len(RETRY_WAIT_SECONDS) - 1)])
    raise AssertionError("unreachable")


def check_photo(
    photo: bytes | str | Path,
    card: Card,
    model: VisionModel,
    *,
    calls="per_rule",
    user_context: str = "",
    retries: int = DEFAULT_RETRIES,
    max_calls: int | None = None,
    max_side: int = images.DEFAULT_MAX_SIDE,
    jpeg_quality: int = images.DEFAULT_JPEG_QUALITY,
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
    cache_dir: str | Path | None = None,
) -> PhotoResult:
    """Judge one photo on every rule of `card`. Every answer is a suggestion for a person to
    review, not an approval.

    `photo` is a path or the file's bytes. All calls are sent at once (at most `max_calls` at
    a time when given). Each call is tried up to `retries` more times when it fails in a way
    that can go away (see is_retryable); if a call still fails, its error is raised. With
    `cache_dir`, a photo already checked with the same card, settings, prompt version and
    model is read back instead of sent again.
    """
    if not isinstance(card, Card):
        raise InvalidCard(["card must be a Card"])
    data = Path(photo).read_bytes() if isinstance(photo, (str, Path)) else photo
    groups = call_groups(card, calls)
    settings = {
        "groups": groups,
        "user_context": user_context,
        "max_side": max_side,
        "jpeg_quality": jpeg_quality,
        "max_output_tokens": max_output_tokens,
    }
    cache_file = _cache_file(cache_dir, data, card, model, settings)
    if cache_file is not None and cache_file.is_file():
        try:
            stored = json.loads(cache_file.read_text(encoding="utf-8"))
            return PhotoResult.from_dict({**stored, "cached": True})
        except (ValueError, TypeError, KeyError):
            pass  # a broken cache file is ignored and rewritten

    started = time.monotonic()
    card_data = card.to_dict()
    prepared = images.prepare(data, max_side=max_side, jpeg_quality=jpeg_quality)
    requests = scorer.requests_for(
        card_data,
        prepared.data_url(),
        user_context=user_context,
        groups=groups,
        max_output_tokens=max_output_tokens,
    )
    with ThreadPoolExecutor(max_workers=min(len(requests), max_calls or len(requests))) as pool:
        done = list(pool.map(lambda request: _send(request, model, retries), requests))

    replies = {request.key: checked for request, (checked, *_) in zip(requests, done, strict=True)}
    names = {rule["id"]: rule["name"] for rule in card_data["rules"]}
    infos = tuple(
        CallInfo(
            rules=tuple(names[i] for i in request.rule_ids),
            seconds=round(seconds, 2),
            tries=tries,
            prompt_tokens=(reply.usage or {}).get("prompt_tokens"),
            output_tokens=(reply.usage or {}).get("output_tokens"),
        )
        for request, (_, reply, tries, seconds) in zip(requests, done, strict=True)
    )
    first = done[0][1]
    result = PhotoResult(
        rules=tuple(
            RuleResult(
                name=a["name"],
                level=a["level"],
                justification=a["justification"],
                applies_to=a["applies_to"],
                decided_by=a["decided_by"],
            )
            for a in scorer.answers_from(card_data, replies)
        ),
        card=card.name,
        card_fingerprint=card.fingerprint(),
        prompt_version=scorer.PROMPT_VERSION,
        model=first.returned_model or first.requested_model,
        picture_kinds=replies.get(scorer.KINDS),
        calls=infos,
        seconds=round(time.monotonic() - started, 2),
        prompt_tokens=_total(i.prompt_tokens for i in infos),
        output_tokens=_total(i.output_tokens for i in infos),
    )
    if cache_file is not None:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        temp = cache_file.with_suffix(f".{threading.get_ident()}.tmp")
        temp.write_text(json.dumps(result.to_dict()), encoding="utf-8")
        try:
            temp.replace(cache_file)  # written whole or not at all
        except PermissionError:
            # Windows refuses the replace while another thread replaces the same file; that
            # thread writes the same result for the same key, so its copy is kept.
            temp.unlink(missing_ok=True)
            if not cache_file.exists():
                raise
    return result


def _total(values) -> int | None:
    values = list(values)
    return None if any(v is None for v in values) else sum(values)


def model_label(model) -> str:
    """Which model answers, as the cache key records it."""
    return getattr(model, "label", None) or f"{type(model).__name__}:{getattr(model, 'model', '')}"


def _cache_file(cache_dir, data: bytes, card: Card, model, settings: dict) -> Path | None:
    """Everything that can change a result: the photo, the card, the settings, the prompt and
    image-prep versions, and which model answers."""
    if cache_dir is None:
        return None
    parts = {
        "photo": hashlib.sha256(data).hexdigest(),
        "card": card.fingerprint(),
        "model": model_label(model),
        "versions": [scorer.PROMPT_VERSION, images.PREP_VERSION],
        **settings,
    }
    key = hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:32]
    return Path(cache_dir) / f"{key}.json"
