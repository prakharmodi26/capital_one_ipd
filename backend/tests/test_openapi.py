from django.test import Client


def test_openapi_schema_is_served():
    response = Client().get("/api/schema")
    assert response.status_code == 200
    assert b"openapi" in response.content


def test_swagger_ui_is_served():
    assert Client().get("/api/docs").status_code == 200
