"""Immutable guideline versions and transactional activation of the singleton pointer."""

from hashlib import sha256

from django.db import connection, transaction
from django.db.models import Exists, OuterRef
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied, ValidationError

from modules.accounts.models import User
from modules.guidelines import cards
from modules.guidelines.models import ActiveGuideline, GuidelineActivation, GuidelineVersion
from shared.api.exceptions import Conflict, InvalidAnswerCard

CONTRACT_VERSION = "1"


def versions():
    return GuidelineVersion.objects.select_related("created_by").annotate(
        is_active=Exists(ActiveGuideline.objects.filter(guideline_version_id=OuterRef("pk")))
    )


def active_version():
    return get_object_or_404(versions(), is_active=True)


def _require_admin(actor):
    if not User.objects.filter(
        pk=actor.pk, role=User.Role.ADMIN, status=User.Status.ACTIVE
    ).exists():
        raise PermissionDenied("Administrator access is required.")


def _locked_active():
    pointer = ActiveGuideline.objects.select_for_update().filter(pk=1).first()
    if pointer is None:
        # No row exists to lock on the first save. Serialize bootstrap, then recheck.
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(74101, 1)")
        pointer = ActiveGuideline.objects.select_for_update().filter(pk=1).first()
    return pointer


def _activate(version, pointer, actor, action=GuidelineActivation.Action.ACTIVATE):
    GuidelineActivation.objects.create(
        guideline_version=version,
        previous_version_id=pointer.guideline_version_id if pointer else None,
        actor=actor,
        action=action,
    )
    if pointer is None:
        ActiveGuideline.objects.create(guideline_version=version)
    else:
        pointer.guideline_version = version
        pointer.save(update_fields=["guideline_version"])
    return versions().get(pk=version.pk)


def checked_card(answer_card):
    """The card to save, in the current format. 422 with the problems otherwise."""
    if answer_card is None:
        raise InvalidAnswerCard({"answer_card": "Add the rules before saving."})
    card = cards.normalize_card(answer_card)
    problems = cards.validate_card(card)
    if problems:
        raise InvalidAnswerCard({"answer_card": problems[:20]})
    return card


def require_current_card(answer_card):
    """409 when a card exists but is in an older format, which new analyses cannot use."""
    if answer_card and not cards.is_current(answer_card):
        raise Conflict(
            "ANSWER_CARD_OUTDATED",
            "The active guideline's answer card uses an older format. An admin needs to save "
            "its rules again before photos can be analyzed.",
        )


@transaction.atomic
def save_version(*, markdown, expected_sequence, actor, answer_card=None):
    pointer = _locked_active()
    _require_admin(actor)
    current_sequence = pointer.guideline_version.sequence if pointer else 0
    if expected_sequence != current_sequence:
        raise Conflict("GUIDELINE_CONFLICT", "The guideline changed after you opened it.")
    if not isinstance(markdown, str):
        raise ValidationError({"markdown": "Not a valid string."})
    card = checked_card(answer_card)
    latest_sequence = GuidelineVersion.objects.values_list("sequence", flat=True).first() or 0
    version = GuidelineVersion.objects.create(
        sequence=latest_sequence + 1,
        markdown=markdown,
        content_hash=sha256(markdown.encode("utf-8")).hexdigest(),
        contract_version=CONTRACT_VERSION,
        answer_card=card,
        created_by=actor,
    )
    return _activate(version, pointer, actor)


@transaction.atomic
def activate_version(version_id, *, actor, expected_sequence=None):
    """Point the active guideline at a saved version.

    Activating an older version than the current one is recorded as a rollback.
    When `expected_sequence` is given and the active version has moved on, the
    activation is rejected so a stale rollback cannot silently undo newer work.
    """
    pointer = _locked_active()
    _require_admin(actor)
    version = get_object_or_404(GuidelineVersion, pk=version_id)
    current_sequence = pointer.guideline_version.sequence if pointer else 0
    if expected_sequence is not None and expected_sequence != current_sequence:
        raise Conflict("GUIDELINE_CONFLICT", "The guideline changed after you opened it.")
    action = (
        GuidelineActivation.Action.ROLLBACK
        if version.sequence < current_sequence
        else GuidelineActivation.Action.ACTIVATE
    )
    return _activate(version, pointer, actor, action)


def _same_text(a: str, b: str) -> bool:
    """Equal guideline text, ignoring line endings and outer whitespace."""
    return a.replace("\r\n", "\n").strip() == b.replace("\r\n", "\n").strip()


def version_with_card_for(markdown):
    """Newest of the recent saved versions with this text and a current card, or None."""
    for version in GuidelineVersion.objects.order_by("-sequence")[:50]:
        if cards.is_current(version.answer_card) and _same_text(version.markdown, markdown):
            return version
    return None
