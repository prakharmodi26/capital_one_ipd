import uuid

import pytest
from django.test import Client

pytestmark = pytest.mark.urls("tests.api_test_urls")


@pytest.fixture
def client():
    return Client(raise_request_exception=False)


def test_response_carries_generated_request_id(client):
    rid = client.get("/detail")["X-Request-ID"]
    assert str(uuid.UUID(rid)) == rid


def test_valid_incoming_request_id_is_kept(client):
    rid = str(uuid.uuid4())
    assert client.get("/detail", HTTP_X_REQUEST_ID=rid)["X-Request-ID"] == rid


def test_garbage_incoming_request_id_is_replaced(client):
    rid = client.get("/detail", HTTP_X_REQUEST_ID="<script>")["X-Request-ID"]
    assert str(uuid.UUID(rid)) == rid


def test_single_resource_is_wrapped_in_data(client):
    assert client.get("/detail").json() == {"data": {"id": "abc"}}


def test_list_is_paginated_in_envelope(client):
    body = client.get("/items?page=2&page_size=10").json()
    assert len(body["data"]) == 10
    assert body["pagination"] == {
        "page": 2,
        "page_size": 10,
        "total_items": 30,
        "total_pages": 3,
    }


def test_page_size_is_capped(client):
    assert client.get("/items?page_size=9999").json()["pagination"]["page_size"] == 100


def test_not_found_uses_error_envelope_with_request_id(client):
    response = client.get("/missing")
    error = response.json()["error"]
    assert response.status_code == 404
    assert error["code"] == "NOT_FOUND"
    assert error["request_id"] == response["X-Request-ID"]
    assert error["field_errors"] == []


def test_validation_error_lists_field_errors(client):
    response = client.post("/detail", {"name": "x"}, content_type="application/json")
    error = response.json()["error"]
    assert response.status_code == 400
    assert error["code"] == "VALIDATION_ERROR"
    assert error["field_errors"] == [{"field": "qty", "message": "This field is required."}]


def test_unhandled_exception_is_500_without_internals(client):
    response = client.get("/boom")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "secret internals" not in response.content.decode()
