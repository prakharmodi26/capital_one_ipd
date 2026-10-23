import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client

from modules.accounts.models import User
from modules.audit.models import AuditEvent

pytestmark = pytest.mark.django_db
PASSWORD = "correct-horse-battery-9"


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("BOOTSTRAP_ADMIN_EMAIL", "Root@Example.com")
    monkeypatch.setenv("BOOTSTRAP_ADMIN_USERNAME", "root")
    monkeypatch.setenv("BOOTSTRAP_ADMIN_PASSWORD", PASSWORD)


def test_creates_admin_with_hashed_password_and_audit_event(env):
    call_command("bootstrap_admin")
    admin = User.objects.get()
    assert admin.role == User.Role.ADMIN and admin.email == "root@example.com"
    assert admin.password.startswith("argon2$") and PASSWORD not in admin.password
    event = AuditEvent.objects.get(action="user.bootstrap_admin")
    assert event.target_id == str(admin.pk) and event.actor is None


def test_second_run_changes_nothing(env, capsys):
    call_command("bootstrap_admin")
    call_command("bootstrap_admin")
    assert User.objects.count() == 1 and AuditEvent.objects.count() == 1
    assert "already exists" in capsys.readouterr().out


def test_noop_when_any_admin_exists_even_with_different_details(env, monkeypatch):
    User.objects.create_user("other@example.com", "other", PASSWORD, role=User.Role.ADMIN)
    call_command("bootstrap_admin")
    assert list(User.objects.values_list("username", flat=True)) == ["other"]


@pytest.mark.parametrize("password", ["12345678", "Zq8!mvR2x"])
def test_rejects_weak_password(env, monkeypatch, password):
    monkeypatch.setenv("BOOTSTRAP_ADMIN_PASSWORD", password)
    with pytest.raises(CommandError):
        call_command("bootstrap_admin")
    assert not User.objects.exists()


def test_rejects_invalid_email(env):
    with pytest.raises(CommandError):
        call_command("bootstrap_admin", email="not-an-email")
    assert not User.objects.exists()


def test_bootstrapped_admin_can_log_in_through_the_api(env):
    call_command("bootstrap_admin")
    client = Client()
    response = client.post(
        "/api/v1/auth/login",
        {"email": "root@example.com", "password": PASSWORD},
        content_type="application/json",
    )
    assert response.status_code == 200
    assert response.json()["data"]["user"]["role"] == "admin"
    assert client.get("/api/v1/auth/session").json()["data"]["user"]["username"] == "root"


def test_wrong_password_and_deactivated_admin_cannot_log_in(env):
    call_command("bootstrap_admin")
    body = {"email": "root@example.com", "password": "wrong-password-1"}
    assert (
        Client().post("/api/v1/auth/login", body, content_type="application/json").status_code
        == 401
    )
    User.objects.get().deactivate()
    good = {"email": "root@example.com", "password": PASSWORD}
    response = Client().post("/api/v1/auth/login", good, content_type="application/json")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_session_is_rejected_after_deactivation(env):
    call_command("bootstrap_admin")
    client = Client()
    good = {"email": "root@example.com", "password": PASSWORD}
    client.post("/api/v1/auth/login", good, content_type="application/json")
    User.objects.get().deactivate()
    assert client.get("/api/v1/auth/session").status_code == 401
