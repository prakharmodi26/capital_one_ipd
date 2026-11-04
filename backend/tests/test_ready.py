from unittest import mock

import pytest
from django.db import OperationalError, connections
from django.test import Client


@pytest.mark.django_db
def test_ready_when_database_answers():
    response = Client().get("/api/v1/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"database": "ok", "storage": "ok"}}


@pytest.mark.django_db
def test_not_ready_when_database_is_down():
    with mock.patch.object(
        connections["default"], "cursor", side_effect=OperationalError("connection refused")
    ):
        response = Client().get("/api/v1/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "unavailable",
        "checks": {"database": "error", "storage": "ok"},
    }


@pytest.mark.django_db
def test_not_ready_when_storage_is_down():
    from shared.storage import MemoryStorage, StorageUnavailable

    with mock.patch.object(MemoryStorage, "check", side_effect=StorageUnavailable):
        response = Client().get("/api/v1/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "unavailable",
        "checks": {"database": "ok", "storage": "error"},
    }
