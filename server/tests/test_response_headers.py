"""The headers of every kind of answer, in a local run and in a deployment."""

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete

from server.api.app import create_app
from server.api.response_headers import ANSWER_HEADERS, source_hash
from server.config.settings import Settings
from server.domain.webhooks.models import WebhookRecording
from server.tests.conftest import DEPLOYMENT

STYLE = "\n  body { margin: 0 }\n"
SCRIPT = "_expo/static/js/web/entry-c722b5f9.js"
CALLBACK = "/api/v1/auth/hevy/callback"
PAGE_POLICY = (
    "default-src 'none'; script-src 'self';"
    f" style-src {source_hash(STYLE)} {source_hash('')}; connect-src 'self';"
    " base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)
# A page, an address inside the app, an asset, and a page the browser already has.
PAGES = ["/", "/sign-in/return", f"/{SCRIPT}", "/metadata.json"]
ANSWERS = {
    "health": ("GET", "/health", 200),
    "wrong method": ("DELETE", "/health", 405),
    "without a session": ("GET", "/api/v1/session", 401),
    "list": ("GET", "/api/v1/programs", 200),
    "invalid": ("POST", "/api/v1/preview", 422),
    "unknown": ("GET", "/api/v1/nothing", 404),
    "write to a page": ("POST", "/changes/12", 404),
    "callback": ("GET", CALLBACK, 303),
    "authorization server": ("GET", "/.well-known/oauth-authorization-server", 200),
    "authorization refused": ("GET", "/oauth/authorize", 400),
    "token refused": ("POST", "/oauth/token", 400),
    "protected resource": ("GET", "/.well-known/oauth-protected-resource/mcp", 200),
    "tools asked at another host": ("POST", "/mcp", 421),
    "error of ours": ("GET", "/api/v1/broken", 500),
}


def app_with_a_page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    (tmp_path / SCRIPT).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / SCRIPT).write_text("run()")
    (tmp_path / "metadata.json").write_text("{}")
    page = f'<!doctype html><style id="reset">{STYLE}</style><script src="/{SCRIPT}"></script>'
    # As an editor on Windows would leave it: a browser reads it with plain line ends.
    (tmp_path / "index.html").write_bytes(page.replace("\n", "\r\n").encode())
    monkeypatch.setenv("WEB_APP_DIRECTORY", str(tmp_path))
    app = create_app()

    @app.get("/api/v1/broken")
    def fail() -> None:
        raise RuntimeError("ours")

    return app


@pytest.fixture
def local(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("ENVIRONMENT", "local")
    app = app_with_a_page(tmp_path, monkeypatch)
    return TestClient(app, raise_server_exceptions=False, follow_redirects=False)


@pytest.fixture
def deployed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, database: Engine) -> TestClient:
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    address = database.url.render_as_string(hide_password=False)
    for name, value in (DEPLOYMENT | {"DATABASE_URL": address}).items():
        monkeypatch.setenv(name, value)
    app = app_with_a_page(tmp_path, monkeypatch)
    return TestClient(app, raise_server_exceptions=False, follow_redirects=False)


@pytest.fixture(params=["local", "deployed"])
def either(request: pytest.FixtureRequest) -> TestClient:
    client: TestClient = request.getfixturevalue(request.param)
    return client


@pytest.mark.parametrize("path", PAGES)
def test_a_page_and_what_it_loads_carry_the_policy_of_the_build(
    either: TestClient, path: str
) -> None:
    response = either.get(path)
    assert response.status_code == 200
    headers = response.headers
    assert headers["content-security-policy"] == PAGE_POLICY
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "no-referrer"
    assert headers["x-frame-options"] == "DENY"
    denied = headers["permissions-policy"].split(", ")
    assert {"camera=()", "microphone=()", "geolocation=()", "payment=()"} <= set(denied)
    assert all(feature.endswith("=()") for feature in denied)


@pytest.mark.parametrize("path", [*PAGES, CALLBACK])
def test_no_opener_policy_is_sent_that_could_empty_the_storage_sign_in_comes_back_to(
    either: TestClient, path: str
) -> None:
    assert "cross-origin-opener-policy" not in either.get(path).headers


def test_a_page_that_has_not_changed_keeps_its_headers(either: TestClient) -> None:
    etag = either.get("/").headers["etag"]
    response = either.get("/", headers={"if-none-match": etag})
    assert (response.status_code, response.headers["content-security-policy"]) == (304, PAGE_POLICY)


@pytest.mark.parametrize("name", ANSWERS)
def test_every_answer_of_the_api_loads_nothing_and_is_for_this_origin(
    either: TestClient, name: str
) -> None:
    method, path, status = ANSWERS[name]
    response = either.request(method, path)
    assert response.status_code == status
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-security-policy"] == (
        "default-src 'none'; frame-ancestors 'none'"
    )
    assert response.headers["cross-origin-resource-policy"] == "same-origin"


def test_a_webhook_is_answered_as_before(
    local: TestClient, deployed: TestClient, database: Engine
) -> None:
    for client, status in ((local, 200), (deployed, 401)):
        response = client.post("/webhooks/hevy", content=b"{}")
        assert response.status_code == status
        assert response.headers.items() >= {
            (name.lower(), value) for name, value in ANSWER_HEADERS.items()
        }
    with database.begin() as connection:
        assert connection.execute(delete(WebhookRecording)).rowcount == 1


def test_the_callback_still_says_what_not_to_keep_and_not_to_tell(either: TestClient) -> None:
    headers = either.get(CALLBACK).headers
    assert headers["location"].endswith("/sign-in/return#error=sign_in_expired")
    assert (headers["cache-control"], headers["referrer-policy"]) == ("no-store", "no-referrer")


@pytest.mark.parametrize("path", ["/", f"/{SCRIPT}", "/health", "/api/v1/nothing", CALLBACK])
def test_only_a_deployment_tells_the_browser_to_stay_with_https(
    local: TestClient, deployed: TestClient, path: str
) -> None:
    name = "strict-transport-security"
    assert name not in local.get(path).headers
    # The domain is the host's, so nothing is said about its other names.
    assert deployed.get(path).headers[name] == "max-age=31536000"


@pytest.mark.parametrize("path", ["/api/v1/session", "/api/v1/program", "/health", "/"])
def test_no_other_origin_is_given_permission(either: TestClient, path: str) -> None:
    origin = {"origin": "https://elsewhere.test"}
    asked = {
        "access-control-request-method": "POST",
        "access-control-request-headers": "authorization,content-type",
    }
    preflight = either.options(path, headers=origin | asked)
    assert preflight.status_code in (404, 405)
    for response in (preflight, either.get(path, headers=origin)):
        assert not [name for name in response.headers if name.startswith("access-control-")]


def test_only_the_documentation_of_a_local_run_has_no_policy(
    local: TestClient, deployed: TestClient
) -> None:
    """It loads its scripts from elsewhere, and is no page of a deployment."""
    for path in ("/docs", "/redoc"):
        page = local.get(path)
        assert "content-security-policy" not in page.headers
        assert page.headers["x-content-type-options"] == "nosniff"
        assert deployed.get(path).headers["content-security-policy"] == PAGE_POLICY


def test_no_header_of_a_page_is_sent_twice(either: TestClient) -> None:
    headers = either.get("/").headers
    names = [name for name, _ in headers.multi_items()]
    assert len(names) == len(set(names))


@pytest.mark.usefixtures("deployment")
def test_a_deployment_that_serves_no_pages_has_a_policy_on_every_address() -> None:
    response = TestClient(create_app()).get("/docs")
    assert response.status_code == 404
    assert response.headers["content-security-policy"] == ANSWER_HEADERS["Content-Security-Policy"]
