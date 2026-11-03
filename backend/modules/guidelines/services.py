"""Immutable guideline versions and transactional activation of the singleton pointer."""

from hashlib import sha256

from django.conf import settings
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


def checked_card(answer_card, markdown):
    """Return the card in its current shape, or raise 422 naming every problem.

    The card must satisfy the meta-schema, keep the locked photo summary, have unique
    ids, and carry the hash of exactly this Markdown (so it was generated from it).
    """
    if answer_card is None:
        if settings.GUIDELINE_REQUIRE_ANSWER_CARD:
            raise InvalidAnswerCard({"answer_card": "Generate an answer card before saving."})
        return None
    card = cards.normalize_card(answer_card)
    problems = cards.validate_card(card, markdown)
    if problems:
        raise InvalidAnswerCard({"answer_card": problems[:20]})
    return card


@transaction.atomic
def save_version(*, markdown, expected_sequence, actor, answer_card=None):
    pointer = _locked_active()
    _require_admin(actor)
    current_sequence = pointer.guideline_version.sequence if pointer else 0
    if expected_sequence != current_sequence:
        raise Conflict("GUIDELINE_CONFLICT", "The guideline changed after you opened it.")
    if not isinstance(markdown, str) or not markdown.strip():
        raise ValidationError({"markdown": "This field may not be blank."})
    card = checked_card(answer_card, markdown)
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


def version_with_card_for(markdown):
    """Newest saved version whose card was generated from exactly this text, or None."""
    wanted = cards.guideline_hash(markdown)
    candidates = GuidelineVersion.objects.exclude(answer_card=None).order_by("-sequence")
    for version in candidates[:50]:
        if version.answer_card.get("guideline_hash") == wanted:
            return version
    return None
