"""The two things most users want: turn a guideline into a card, and check a photo against it."""

from __future__ import annotations

from pathlib import Path

from brandcheck import analysis, cards, compiler, images, score
from brandcheck.model import VisionModel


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


def check_photo(
    photo: bytes | str | Path,
    card: dict,
    model: VisionModel,
    *,
    user_context: str = "",
    summary: bool = True,
    max_side: int = images.DEFAULT_MAX_SIDE,
    jpeg_quality: int = images.DEFAULT_JPEG_QUALITY,
    max_output_tokens: int = analysis.DEFAULT_MAX_OUTPUT_TOKENS,
    logprobs: bool = True,
) -> dict:
    """Score one photo against a card. Every score is a suggestion for a person to review.

    `photo` is the file's bytes or a path. Returns a dict with brand_score, answers (one per
    criterion, with score, confidence and evidence), mood, summary (or None) and model.
    """
    data = Path(photo).read_bytes() if isinstance(photo, (str, Path)) else photo
    card = load_card(card)
    prepared = images.prepare(data, max_side=max_side, jpeg_quality=jpeg_quality)
    answers, mood, reply = analysis.answer_card(
        card,
        prepared.data_url(),
        model,
        user_context=user_context,
        max_output_tokens=max_output_tokens,
        logprobs=logprobs,
    )
    photo_summary = (
        analysis.summarize_photo(prepared.data_url(), model, user_context=user_context)
        if summary
        else None
    )
    return {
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