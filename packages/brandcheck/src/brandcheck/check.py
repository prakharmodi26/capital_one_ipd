"""The two things most users want: turn a guideline into a card, and check a photo against it."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path

from brandcheck import analysis, cards, compiler, images, score
from brandcheck.model import ModelUnavailable, VisionModel

DEFAULT_RETRIES = 2
RETRY_WAIT_SECONDS = (2, 5, 10)  # wait before retry 1, 2, 3 (and 10s after that)
_sleep = time.sleep  # replaced in tests


class InvalidCard(ValueError):
    """The card does not match the answer-card contract. `problems` says why."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems)[:400])
        self.problems = problems


def make_card(markdown: str, model: VisionModel, *, tries: int = 2, timeout: float = 600.0):
    """Guideline Markdown to an answer card.

    Returns {"card", "quote_warnings", "attempts"}. Raises compiler.CompileFailed when the model
    never gives a valid card.
    """
    return compiler.compile_card(markdown, model, tries=tries, timeout=timeout)


def load_card(card: dict, markdown: str | None = None) -> dict:
    """Bring a card to the current shape and check it. With `markdown`, the card must have
    been made from exactly that guideline text. Raises InvalidCard."""
    card = cards.normalize_card(card)
    problems = cards.validate_card(card, markdown)
    if problems:
        raise InvalidCard(problems)
    return card


def is_retryable(exc: Exception) -> bool:
    """True for problems that often go away on a second try: a timeout, a dropped connection,
    a busy or broken server (429, 5xx), or a reply that was cut off or not valid JSON.
    Missing settings, a bad card, a bad image or a reply cut off at the output limit will fail
    the same way every time."""
    if isinstance(exc, analysis.AnswerCutOff):
        return False
    if isinstance(exc, analysis.AnswerFailed):
        return True
    if isinstance(exc, ModelUnavailable):
        if exc.kind == "http":
            return exc.status_code is None or exc.status_code == 429 or exc.status_code >= 500
        return exc.kind != "not_configured"
    return False


def _with_retries(call, retries: int):
    for attempt in range(retries + 1):
        try:
            return call()
        except Exception as exc:
            if attempt == retries or not is_retryable(exc):
                raise
            _sleep(RETRY_WAIT_SECONDS[min(attempt, len(RETRY_WAIT_SECONDS) - 1)])


def check_photo(
    photo: bytes | str | Path,
    card: dict,
    model: VisionModel,
    *,
    user_context: str = "",
    summary: bool = True,
    retries: int = DEFAULT_RETRIES,
    max_side: int = images.DEFAULT_MAX_SIDE,
    jpeg_quality: int = images.DEFAULT_JPEG_QUALITY,
    max_output_tokens: int = analysis.DEFAULT_MAX_OUTPUT_TOKENS,
    logprobs: bool = True,
    cache_dir: str | Path | None = None,
) -> dict:
    """Score one photo against a card. Every score is a suggestion for a person to review.

    `photo` is the file's bytes or a path. Each model call is tried up to `retries` more times
    when it fails in a way that can go away (see is_retryable). With `cache_dir`, a photo
    already scored with the same card, settings and model is read back instead of sent again.
    Returns a dict with brand_score, answers (one per criterion, with score, confidence and
    evidence), mood, summary (or None), model and cached.
    """
    data = Path(photo).read_bytes() if isinstance(photo, (str, Path)) else photo
    card = load_card(card)
    cache_file = None
    if cache_dir is not None:
        key = _cache_key(
            data,
            card,
            model,
            user_context=user_context,
            summary=summary,
            max_side=max_side,
            jpeg_quality=jpeg_quality,
            max_output_tokens=max_output_tokens,
            logprobs=logprobs,
        )
        cache_file = Path(cache_dir) / f"{key}.json"
        if cache_file.is_file():
            try:
                return {**json.loads(cache_file.read_text(encoding="utf-8")), "cached": True}
            except ValueError:
                pass  # a broken cache file is ignored and rewritten
    prepared = images.prepare(data, max_side=max_side, jpeg_quality=jpeg_quality)
    answers, mood, reply = _with_retries(
        lambda: analysis.answer_card(
            card,
            prepared.data_url(),
            model,
            user_context=user_context,
            max_output_tokens=max_output_tokens,
            logprobs=logprobs,
        ),
        retries,
    )
    photo_summary = (
        _with_retries(
            lambda: analysis.summarize_photo(prepared.data_url(), model, user_context=user_context),
            retries,
        )
        if summary
        else None
    )
    result = {
        "brand_score": score.brand_score(answers),
        "answers": answers,
        "mood": mood,
        "summary": photo_summary,
        "model": reply.returned_model or reply.requested_model,
        "versions": {
            "card": cards.CARD_VERSION,
            "prompt": analysis.PROMPT_VERSION,
            "score": score.SCORE_VERSION,
            "prep": images.PREP_VERSION,
        },
    }
    if cache_file is not None:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        temp = cache_file.with_suffix(f".{threading.get_ident()}.tmp")
        temp.write_text(json.dumps(result), encoding="utf-8")
        temp.replace(cache_file)  # written whole or not at all
    return {**result, "cached": False}


def _cache_key(data: bytes, card: dict, model, **settings) -> str:
    """Everything that can change a result: the photo, the card, the settings, the prompt,
    score and image-prep versions, and which model answered."""
    parts = {
        "photo": hashlib.sha256(data).hexdigest(),
        "card": hashlib.sha256(json.dumps(card, sort_keys=True).encode()).hexdigest(),
        "model": f"{type(model).__name__}:{getattr(model, 'model', '')}",
        "versions": [analysis.PROMPT_VERSION, score.SCORE_VERSION, images.PREP_VERSION],
        **settings,
    }
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:32]
