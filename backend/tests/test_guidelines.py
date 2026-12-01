"""Guideline API contract and PostgreSQL transaction/concurrency guarantees."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.db import close_old_connections
from django.test import Client
from rest_framework.exceptions import PermissionDenied

from modules.accounts.models import User
from modules.guidelines import services
from modules.guidelines.models import ActiveGuideline, GuidelineActivation, GuidelineVersion
from shared.api.exceptions import Conflict
from tests.card_helpers import card_for

pytestmark = pytest.mark.django_db
API = "/api/v1/guidelines"
PASSWORD = "guideline-pass-123"


@pytest.fixture
def actor():
    return User.objects.create_user("admin@example.com", "demo_admin", PASSWORD, role="admin")


def sign_in(email):
    client = Client()
    client.post(
        "/api/v1/auth/login",
        {"email": email, "password": PASSWORD},
        content_type="application/json",
    )
    return client


@pytest.fixture
def admin(actor):
    return sign_in(actor.email)


def save(client, markdown, expected_sequence):
    return client.post(
        f"{API}/versions",
        {
            "markdown": markdown,
            "expected_sequence": expected_sequence,
            "answer_card": card_for(markdown),
        },
        content_type="application/json",
    )


def test_api_save_read_activate_preserves_history(admin):
    assert admin.get(f"{API}/active").status_code == 404
    assert admin.get(f"{API}/versions").json()["pagination"]["total_items"] == 0
    markdown = "\n# Brand café\n\nKeep exact whitespace.  \n"
    first_response = save(admin, markdown, 0)
    assert first_response.status_code == 201
    first = first_response.json()["data"]
    assert first["sequence"] == 1 and first["is_active"] is True
    assert first["markdown"] == markdown
    assert first["content_hash"] == sha256(markdown.encode()).hexdigest()
    assert first["contract_version"] == "1" and first["created_by"] == "demo_admin"

    second = save(admin, "# Revised", 1).json()["data"]
    assert second["sequence"] == 2 and second["is_active"] is True
    assert admin.get(f"{API}/active").json()["data"] == second
    old = admin.get(f"{API}/versions/{first['id']}").json()["data"]
    assert old == {**first, "is_active": False}
    history = admin.get(f"{API}/versions?page_size=1").json()
    assert history["data"] == [second]
    assert history["pagination"]["total_items"] == 2
    assert admin.get(f"{API}/versions?page=2&page_size=1").json()["data"] == [old]

    response = admin.post(f"{API}/versions/{first['id']}/activate")
    assert response.status_code == 200 and response.json()["data"] == first
    assert admin.get(f"{API}/active").json()["data"] == first
    assert admin.get(f"{API}/versions/{second['id']}").json()["data"] == {
        **second,
        "is_active": False,
    }
    assert ActiveGuideline.objects.count() == 1
    assert sum(v["is_active"] for v in admin.get(f"{API}/versions").json()["data"]) == 1
    events = list(GuidelineActivation.objects.order_by("created_at"))
    assert [str(e.guideline_version_id) for e in events] == [first["id"], second["id"], first["id"]]
    assert [str(e.previous_version_id) if e.previous_version_id else None for e in events] == [
        None,
        first["id"],
        second["id"],
    ]
    assert all(e.actor.email == "admin@example.com" for e in events)

    # Saving from a reactivated version uses a new sequence, never overwrites version 2.
    third = save(admin, "# After reactivation", 1).json()["data"]
    assert third["sequence"] == 3
    assert GuidelineVersion.objects.get(pk=second["id"]).markdown == "# Revised"


def test_stale_save_and_missing_activation_leave_state_unchanged(admin):
    first = save(admin, "# First", 0).json()["data"]
    response = save(admin, "# Stale", 0)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "GUIDELINE_CONFLICT"
    assert admin.post(f"{API}/versions/{uuid4()}/activate").status_code == 404
    assert admin.get(f"{API}/versions/{uuid4()}").status_code == 404
    assert GuidelineVersion.objects.count() == GuidelineActivation.objects.count() == 1
    assert admin.get(f"{API}/active").json()["data"] == first
    assert admin.patch(f"{API}/versions/{first['id']}", {}).status_code == 405
    assert admin.delete(f"{API}/versions/{first['id']}").status_code == 405


def test_stale_save_is_rejected_then_rollback_restores_earlier_version(admin, actor):
    first = save(admin, "# First", 0).json()["data"]
    # A second editor opened the guideline at the same state as `admin`.
    other = sign_in(actor.email)
    second = save(admin, "# Second", 1).json()["data"]

    stale = save(other, "# Stale edit", 1)
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "GUIDELINE_CONFLICT"
    assert GuidelineVersion.objects.count() == 2
    assert admin.get(f"{API}/active").json()["data"] == second

    rollback = admin.post(
        f"{API}/versions/{first['id']}/activate",
        {"expected_sequence": 2},
        content_type="application/json",
    )
    assert rollback.status_code == 200 and rollback.json()["data"] == first
    assert admin.get(f"{API}/active").json()["data"] == first
    assert GuidelineVersion.objects.get(pk=second["id"]).markdown == "# Second"
    last = GuidelineActivation.objects.order_by("created_at").last()
    assert last.action == GuidelineActivation.Action.ROLLBACK
    assert str(last.previous_version_id) == second["id"]

    # Re-activating a newer version afterwards is a plain activation, not a rollback.
    admin.post(f"{API}/versions/{second['id']}/activate")
    last = GuidelineActivation.objects.order_by("created_at").last()
    assert last.action == GuidelineActivation.Action.ACTIVATE


def test_stale_rollback_is_rejected_and_changes_nothing(admin):
    first = save(admin, "# First", 0).json()["data"]
    second = save(admin, "# Second", 1).json()["data"]
    response = admin.post(
        f"{API}/versions/{first['id']}/activate",
        {"expected_sequence": 1},
        content_type="application/json",
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "GUIDELINE_CONFLICT"
    assert admin.get(f"{API}/active").json()["data"] == second
    assert GuidelineActivation.objects.count() == 2


@pytest.mark.parametrize("markdown", ["", "  \n "])
def test_blank_markdown_saves_when_the_rules_are_given(admin, markdown):
    assert save(admin, markdown, 0).status_code == 201
    assert GuidelineVersion.objects.get().markdown == markdown


def test_write_validation(admin):
    for body in [{}, {"markdown": "# G"}, {"markdown": "# G", "expected_sequence": -1}]:
        assert (
            admin.post(f"{API}/versions", body, content_type="application/json").status_code == 400
        )
    assert GuidelineVersion.objects.count() == 0


def test_regular_users_can_read_but_cannot_write(admin):
    first = save(admin, "# G", 0).json()["data"]
    User.objects.create_user("user@example.com", "demo_user", PASSWORD)
    client = sign_in("user@example.com")
    for path in ["active", "versions", f"versions/{first['id']}"]:
        assert client.get(f"{API}/{path}").status_code == 200
    assert save(client, "# Forbidden", 1).status_code == 403
    assert client.post(f"{API}/versions/{first['id']}/activate").status_code == 403
    assert save(Client(), "# Anonymous", 1).status_code == 401
    assert Client().post(f"{API}/versions/{first['id']}/activate").status_code == 401


def test_guideline_writes_enforce_csrf(actor):
    client = Client(enforce_csrf_checks=True)
    client.get("/api/v1/auth/session")
    csrf = client.cookies["csrftoken"].value
    client.post(
        "/api/v1/auth/login",
        {"email": actor.email, "password": PASSWORD},
        content_type="application/json",
        HTTP_X_CSRFTOKEN=csrf,
    )
    assert save(client, "# No CSRF", 0).status_code == 403
    assert client.post(f"{API}/versions/{uuid4()}/activate").status_code == 403


@pytest.mark.parametrize("status,role", [("deactivated", "admin"), ("active", "user")])
def test_service_rechecks_database_permissions(actor, status, role):
    User.objects.filter(pk=actor.pk).update(status=status, role=role)
    with pytest.raises(PermissionDenied):
        services.save_version(
            markdown="# G", expected_sequence=0, actor=actor, answer_card=card_for("# G")
        )
    with pytest.raises(PermissionDenied):
        services.activate_version(uuid4(), actor=actor)
    assert GuidelineVersion.objects.count() == 0


@pytest.mark.parametrize("initialized", [False, True])
def test_save_is_atomic_if_activation_record_fails(actor, initialized):
    first = (
        services.save_version(
            markdown="# G", expected_sequence=0, actor=actor, answer_card=card_for("# G")
        )
        if initialized
        else None
    )
    with patch.object(GuidelineActivation.objects, "create", side_effect=RuntimeError("failed")):
        with pytest.raises(RuntimeError):
            services.save_version(
                markdown="# New",
                expected_sequence=int(initialized),
                actor=actor,
                answer_card=card_for("# New"),
            )
    assert GuidelineVersion.objects.count() == int(initialized)
    assert GuidelineActivation.objects.count() == int(initialized)
    assert ActiveGuideline.objects.count() == int(initialized)
    if first:
        assert services.active_version().pk == first.pk


def test_saved_versions_and_activation_events_are_append_only(actor):
    version = services.save_version(
        markdown="# Original", expected_sequence=0, actor=actor, answer_card=card_for("# Original")
    )
    event = GuidelineActivation.objects.get()
    version.markdown = "changed"
    event.reason = "changed"
    for record in [version, event]:
        with pytest.raises(ValueError, match="append-only"):
            record.save()
        with pytest.raises(ValueError, match="append-only"):
            record.delete()
    version.refresh_from_db()
    event.refresh_from_db()
    assert version.markdown == "# Original" and event.reason == ""


def concurrent_calls(functions):
    barrier = Barrier(len(functions))

    def run(function):
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            return function()
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=len(functions)) as executor:
        return list(executor.map(run, functions))


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("initialized", [False, True])
def test_concurrent_saves_have_one_winner(actor, initialized):
    if initialized:
        services.save_version(
            markdown="# Initial",
            expected_sequence=0,
            actor=actor,
            answer_card=card_for("# Initial"),
        )

    def attempt():
        try:
            return services.save_version(
                markdown="# Concurrent",
                expected_sequence=int(initialized),
                actor=actor,
                answer_card=card_for("# Concurrent"),
            ).sequence
        except Conflict:
            return "conflict"

    outcomes = concurrent_calls([attempt, attempt])
    assert outcomes.count("conflict") == 1
    assert int(initialized) + 1 in outcomes
    assert (
        GuidelineVersion.objects.count()
        == GuidelineActivation.objects.count()
        == int(initialized) + 1
    )
    assert (
        ActiveGuideline.objects.count() == services.versions().filter(is_active=True).count() == 1
    )


@pytest.mark.django_db(transaction=True)
def test_concurrent_activations_record_a_serial_history(actor):
    first = services.save_version(
        markdown="# First", expected_sequence=0, actor=actor, answer_card=card_for("# First")
    )
    second = services.save_version(
        markdown="# Second", expected_sequence=1, actor=actor, answer_card=card_for("# Second")
    )
    third = services.save_version(
        markdown="# Third", expected_sequence=2, actor=actor, answer_card=card_for("# Third")
    )
    concurrent_calls(
        [
            lambda: services.activate_version(first.pk, actor=actor),
            lambda: services.activate_version(second.pk, actor=actor),
        ]
    )
    events = list(GuidelineActivation.objects.order_by("created_at"))
    assert len(events) == 5
    assert events[3].previous_version_id == third.pk
    assert events[4].previous_version_id == events[3].guideline_version_id
    assert services.active_version().pk == events[4].guideline_version_id
    assert GuidelineVersion.objects.count() == 3
    assert (
        ActiveGuideline.objects.count() == services.versions().filter(is_active=True).count() == 1
    )


def test_activation_rolls_back_event_if_pointer_update_fails(actor):
    first = services.save_version(
        markdown="# First", expected_sequence=0, actor=actor, answer_card=card_for("# First")
    )
    second = services.save_version(
        markdown="# Second", expected_sequence=1, actor=actor, answer_card=card_for("# Second")
    )
    with patch.object(ActiveGuideline, "save", side_effect=RuntimeError("failed")):
        with pytest.raises(RuntimeError):
            services.activate_version(first.pk, actor=actor)
    assert services.active_version().pk == second.pk
    assert GuidelineActivation.objects.count() == 2
    assert GuidelineVersion.objects.count() == 2
