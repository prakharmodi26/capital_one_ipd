import pytest
from django.test import Client

from modules.accounts.models import User
from modules.audit.models import AuditEvent

pytestmark = pytest.mark.django_db
API = "/api/v1"
PASSWORD = "correct-horse-battery-9"


def test_login_and_account_change_are_recorded_and_visible_to_admin():
    admin = User.objects.create_user("admin@example.com", "admin", PASSWORD, role=User.Role.ADMIN)
    target = User.objects.create_user("user@example.com", "user", PASSWORD)
    client = Client()

    login = client.post(
        f"{API}/auth/login",
        {"email": admin.email, "password": PASSWORD},
        content_type="application/json",
    )
    assert login.status_code == 200

    update = client.patch(
        f"{API}/users/{target.pk}",
        {"role": User.Role.ADMIN},
        content_type="application/json",
    )
    assert update.status_code == 200

    response = client.get(f"{API}/audit-events")
    assert response.status_code == 200
    rows = response.json()["data"]
    sign_in = next(row for row in rows if row["action"] == "auth.sign_in")
    change = next(row for row in rows if row["action"] == "user.updated")

    assert sign_in["actor_id"] == str(admin.pk)
    assert sign_in["actor_username"] == admin.username
    assert sign_in["target_id"] == str(admin.pk)
    assert sign_in["after"] == {"category": "success"}
    assert sign_in["correlation_id"] == login["X-Request-ID"]

    assert change["actor_id"] == str(admin.pk)
    assert change["target_id"] == str(target.pk)
    assert change["before"] == {"role": User.Role.USER, "status": User.Status.ACTIVE}
    assert change["after"] == {"role": User.Role.ADMIN, "status": User.Status.ACTIVE}
    assert change["correlation_id"] == update["X-Request-ID"]


def test_failed_sign_in_is_recorded_without_credentials_or_email():
    email = "nobody@example.com"
    password = "wrong-password"
    response = Client().post(
        f"{API}/auth/login",
        {"email": email, "password": password},
        content_type="application/json",
    )

    assert response.status_code == 401
    event = AuditEvent.objects.get(action="auth.sign_in")
    assert event.actor is None
    assert event.target_id == ""
    assert event.after == {"category": "invalid_credentials"}
    assert email not in str(event.before) + str(event.after)
    assert password not in str(event.before) + str(event.after)


def test_sign_out_is_recorded():
    user = User.objects.create_user("user@example.com", "user", PASSWORD)
    client = Client()
    assert (
        client.post(
            f"{API}/auth/login",
            {"email": user.email, "password": PASSWORD},
            content_type="application/json",
        ).status_code
        == 200
    )

    response = client.post(f"{API}/auth/logout")

    assert response.status_code == 204
    event = AuditEvent.objects.get(action="auth.sign_out")
    assert event.actor == user
    assert event.target_id == str(user.pk)
    assert event.after == {"category": "success"}


def test_user_creation_and_password_reset_are_audited():
    admin = User.objects.create_user("admin@example.com", "admin", PASSWORD, role=User.Role.ADMIN)
    client = Client()
    client.force_login(admin)

    created = client.post(
        f"{API}/users",
        {
            "email": "new@example.com",
            "username": "new-user",
            "password": "different-secure-password",
        },
        content_type="application/json",
    )
    assert created.status_code == 201
    user_id = created.json()["data"]["id"]

    reset = client.post(
        f"{API}/users/{user_id}/password-reset",
        {"password": "another-secure-password"},
        content_type="application/json",
    )
    assert reset.status_code == 204

    created_event = AuditEvent.objects.get(action="user.created")
    reset_event = AuditEvent.objects.get(action="user.password_reset")
    assert created_event.actor == admin
    assert created_event.target_id == user_id
    assert created_event.after == {"role": User.Role.USER, "status": User.Status.ACTIVE}
    assert reset_event.actor == admin
    assert reset_event.target_id == user_id
    assert reset_event.after == {"sessions_revoked": True}
    assert "password" not in str(reset_event.after)


def test_rate_limited_sign_in_is_recorded():
    client = Client()
    for expected_status in (401, 401, 401, 429):
        response = client.post(
            f"{API}/auth/login",
            {"email": "unknown@example.com", "password": "wrong-password"},
            content_type="application/json",
        )
        assert response.status_code == expected_status

    assert list(
        AuditEvent.objects.filter(action="auth.sign_in")
        .values_list("after", flat=True)
        .order_by("created_at")
    ) == [
        {"category": "invalid_credentials"},
        {"category": "invalid_credentials"},
        {"category": "invalid_credentials"},
        {"category": "rate_limited"},
    ]


def test_audit_events_cannot_be_edited_or_deleted():
    event = AuditEvent.objects.create(action="auth.sign_in", target_type="user")
    event.action = "changed"
    with pytest.raises(ValueError, match="append-only"):
        event.save()
    with pytest.raises(ValueError, match="append-only"):
        event.delete()
    with pytest.raises(ValueError, match="append-only"):
        AuditEvent.objects.filter(pk=event.pk).update(action="changed")
    with pytest.raises(ValueError, match="append-only"):
        AuditEvent.objects.filter(pk=event.pk).delete()
