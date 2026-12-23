import pytest
from fastapi import FastAPI, HTTPException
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

    @app.get("/structured-detail")
    def refuse_with_a_structured_detail() -> None:
        raise HTTPException(409, detail={"internal": "wording"})

    @app.get("/unlisted-status")
    def refuse_with_an_unlisted_status() -> None:
        raise HTTPException(499, detail="The client went away.")

    @app.get("/unlisted-status-without-detail")
    def refuse_without_a_detail() -> None:
        raise HTTPException(499)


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


def test_a_detail_that_is_not_a_sentence_becomes_the_neutral_one(client: TestClient) -> None:
    response = client.get("/structured-detail")
    assert response.status_code == 409
    assert response.json() == {
        "detail": "Something went wrong. Try again in a moment.",
        "codes": ["conflict"],
        "fields": {},
    }


def test_a_status_python_does_not_list_keeps_its_number_and_the_one_error_shape(
    client: TestClient,
) -> None:
    response = client.get("/unlisted-status")
    assert response.status_code == 499
    assert response.json() == {
        "detail": "The client went away.",
        "codes": ["http_499"],
        "fields": {},
    }


def test_an_unlisted_status_without_a_detail_gets_the_neutral_sentence(client: TestClient) -> None:
    response = client.get("/unlisted-status-without-detail")
    assert response.status_code == 499
    assert response.json()["detail"] == "Something went wrong. Try again in a moment."


def test_the_published_schema_never_carries_the_framework_error_shape(app: FastAPI) -> None:
    assert "HTTPValidationError" not in app.openapi()["components"]["schemas"]
