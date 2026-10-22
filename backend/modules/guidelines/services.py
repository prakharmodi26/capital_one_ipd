"""Immutable guideline versions and transactional activation of the singleton pointer."""

from hashlib import sha256

from django.db import connection, transaction
from django.db.models import Exists, OuterRef
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied, ValidationError

from modules.accounts.models import User
from modules.guidelines.models import ActiveGuideline, GuidelineActivation, GuidelineVersion
from shared.api.exceptions import Conflict
from shared.api.stub_auth import StubUser

CONTRACT_VERSION = "1"


def versions():
    return GuidelineVersion.objects.select_related("created_by").annotate(
        is_active=Exists(ActiveGuideline.objects.filter(guideline_version_id=OuterRef("pk")))
    )


def active_version():
    return get_object_or_404(versions(), is_active=True)


def resolve_guideline_actor(request_user):
    """Bridge the temporary stub identity to a durable, unusable-password User."""
    if isinstance(request_user, StubUser):
        actor, _ = User.objects.get_or_create(
            email=request_user.email.lower(),
            defaults={
                "username": request_user.username,
                "role": request_user.role,
                "password": "!",
            },
        )
        return actor
    return request_user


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


def _activate(version, pointer, actor):
    GuidelineActivation.objects.create(
        guideline_version=version,
        previous_version_id=pointer.guideline_version_id if pointer else None,
        actor=actor,
        action=GuidelineActivation.Action.ACTIVATE,
    )
    if pointer is None:
        ActiveGuideline.objects.create(guideline_version=version)
    else:
        pointer.guideline_version = version
        pointer.save(update_fields=["guideline_version"])
    return versions().get(pk=version.pk)


@transaction.atomic
def save_version(*, markdown, expected_sequence, actor):
    pointer = _locked_active()
    _require_admin(actor)
    current_sequence = pointer.guideline_version.sequence if pointer else 0
    if expected_sequence != current_sequence:
        raise Conflict("GUIDELINE_CONFLICT", "The guideline changed after you opened it.")
    if not isinstance(markdown, str) or not markdown.strip():
        raise ValidationError({"markdown": "This field may not be blank."})
    latest_sequence = GuidelineVersion.objects.values_list("sequence", flat=True).first() or 0
    version = GuidelineVersion.objects.create(
        sequence=latest_sequence + 1,
        markdown=markdown,
        content_hash=sha256(markdown.encode("utf-8")).hexdigest(),
        contract_version=CONTRACT_VERSION,
        created_by=actor,
    )
    return _activate(version, pointer, actor)


@transaction.atomic
def activate_version(version_id, *, actor):
    pointer = _locked_active()
    _require_admin(actor)
    version = get_object_or_404(GuidelineVersion, pk=version_id)
    return _activate(version, pointer, actor)
