from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from server.api.app import create_app
from server.config.settings import Settings

PAGE = "<!doctype html><title>Ninety</title>"
SCRIPT = "_expo/static/js/web/entry-c722b5f9.js"
NOT_FOUND = {"detail": "Not Found", "codes": ["not_found"], "fields": {}}


@pytest.fixture
def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    """The service as it runs in the image: an export beside a file that is not part of it."""
    (tmp_path / "secret.txt").write_text("not for the web")
    export = tmp_path / "dist"
    (export / SCRIPT).parent.mkdir(parents=True)
    (export / SCRIPT).write_text("run()")
    (export / "metadata.json").write_text("{}")
    (export / "index.html").write_text(PAGE)
    monkeypatch.setenv("WEB_APP_DIRECTORY", str(export))
    return create_app()


def test_a_hashed_file_is_served_as_it_is_and_cached_for_good(client: TestClient) -> None:
    response = client.get(f"/{SCRIPT}")
    assert (response.status_code, response.text) == (200, "run()")
    assert response.headers["content-type"].startswith("text/javascript")
    assert response.headers["cache-control"] == "public, max-age=31536000, immutable"


def test_a_file_without_a_hash_is_not_used_without_asking(client: TestClient) -> None:
    response = client.get("/metadata.json")
    assert (response.text, response.headers["cache-control"]) == ("{}", "no-cache")


# The last three are pages because the export has no such file. A page must never be cached under
# the address of a hashed file.
@pytest.mark.parametrize(
    "path", ["/", "/index.html", "/changes/12", "/apiary", "/assets", "/assets/gone.png", "/%00"]
)
def test_any_other_address_is_the_page_and_is_not_cached(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert (response.status_code, response.text) == (200, PAGE)
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "no-cache"


def test_the_page_the_browser_returns_to_sends_no_referrer(client: TestClient) -> None:
    assert client.get("/sign-in/return").headers["referrer-policy"] == "no-referrer"


def test_an_unchanged_page_is_confirmed_without_sending_it_again(client: TestClient) -> None:
    etag = client.get("/").headers["etag"]
    response = client.get("/", headers={"if-none-match": etag})
    assert (response.status_code, response.headers["cache-control"]) == (304, "no-cache")


@pytest.mark.parametrize(
    "path",
    [
        "/api",
        "/api/v1/nothing",
        "//api/v1/nothing",
        "/mcp/nothing",
        "/webhooks",
        "/webhooks/nothing",
        "/oauth",
        "/oauth/nothing",
        "/.well-known/oauth-protected-resource",
        "/.well-known/oauth-protected-resource/mcp/nothing",
        "/.well-known/openid-configuration",
    ],
)
def test_an_unknown_api_path_is_a_json_404_even_for_a_browser(
    client: TestClient, path: str
) -> None:
    response = client.get(f"http://testserver{path}", headers={"accept": "text/html"})
    assert (response.status_code, response.json()) == (404, NOT_FOUND)


def test_a_write_to_an_unknown_address_is_a_json_404(client: TestClient) -> None:
    response = client.post("/changes/12")
    assert (response.status_code, response.json()) == (404, NOT_FOUND)


def test_a_file_outside_the_export_is_never_served(client: TestClient) -> None:
    assert client.get("/%2e%2e/secret.txt").text == PAGE


def test_health_is_answered_by_the_api(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}
    refused = client.delete("/health")
    assert (refused.status_code, refused.headers["allow"]) == (405, "GET")


@pytest.mark.parametrize("value", [None, ""])
def test_without_the_setting_nothing_is_served_but_the_api(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, value: str | None
) -> None:
    # The working directory is what an empty path would mean.
    (tmp_path / "index.html").write_text(PAGE)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setenv("ENVIRONMENT", "local")
    monkeypatch.delenv("WEB_APP_DIRECTORY", raising=False)
    if value is not None:
        monkeypatch.setenv("WEB_APP_DIRECTORY", value)
    client = TestClient(create_app())
    assert (client.get("/").status_code, client.get("/").json()) == (404, NOT_FOUND)
    assert client.get("/health").json() == {"status": "ok"}


def test_a_missing_export_stops_the_start(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("WEB_APP_DIRECTORY", str(tmp_path / "gone"))
    with pytest.raises(RuntimeError, match="does not exist"):
        create_app()
