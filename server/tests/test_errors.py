import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel


class Lift(BaseModel):
    reps: int


@pytest.fixture(autouse=True)
def failing_routes(app: FastAPI) -> None:
    @app.post("/lifts")
    def add_lift(lift: Lift) -> None: ...

    @app.get("/broken/{token}")
    def fail(token: str) -> None:
        raise RuntimeError("internal wording")


def test_an_invalid_field_is_named_in_the_one_error_shape(client: TestClient) -> None:
    response = client.post("/lifts", json={"reps": "many"})
    assert response.status_code == 422
    assert response.json() == {
        "detail": "The request is not valid.",
        "codes": ["invalid_request"],
        "fields": {
            "reps": ["Input should be a valid integer, unable to parse string as an integer"]
        },
    }


def test_malformed_json_names_no_field(client: TestClient) -> None:
    response = client.post("/lifts", content="{", headers={"content-type": "application/json"})
    assert (response.status_code, response.json()["fields"]) == (422, {})


def test_an_unhandled_exception_is_a_neutral_json_500(client: TestClient) -> None:
    response = client.get("/broken/abc")
    assert response.status_code == 500
    assert response.json() == {
        "detail": "Something went wrong. Try again in a moment.",
        "codes": ["internal_error"],
        "fields": {},
    }


def test_an_unhandled_exception_logs_the_route_and_not_the_path(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    client.get("/broken/abc")
    logged = [record.getMessage() for record in caplog.records if record.name.startswith("server")]
    assert logged == ["Unhandled exception in GET /broken/{token}"]


def test_a_refused_method_keeps_its_headers_in_the_one_error_shape(client: TestClient) -> None:
    response = client.delete("/health")
    assert response.json() == {
        "detail": "Method Not Allowed",
        "codes": ["method_not_allowed"],
        "fields": {},
    }
    assert response.headers["allow"] == "GET"


def test_the_published_schema_never_carries_the_framework_error_shape(app: FastAPI) -> None:
    assert "HTTPValidationError" not in app.openapi()["components"]["schemas"]
