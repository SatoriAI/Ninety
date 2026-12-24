from base64 import b64encode

import pytest
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from pydantic import ValidationError

from server.api.app import create_app
from server.config.settings import REPOSITORY_ROOT, Settings
from server.hevy.oauth import HevyOAuthClient
from server.tests.conftest import DEPLOYMENT


@pytest.fixture(autouse=True)
def empty_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)


def test_every_setting_is_listed_in_the_example_file() -> None:
    listed = dotenv_values(REPOSITORY_ROOT / ".env.example")
    assert {name.upper() for name in Settings.model_fields} - listed.keys() == set()


def test_a_deployment_must_name_its_environment() -> None:
    with pytest.raises(ValidationError, match="environment"):
        Settings()


@pytest.mark.usefixtures("deployment")
def test_a_deployment_starts_with_every_required_setting() -> None:
    assert Settings().public_url == "https://ninety.test"


@pytest.mark.usefixtures("deployment")
# Written out, because a list taken from the settings loses a case with the guard it holds.
@pytest.mark.parametrize(
    "name",
    [
        "DATABASE_URL",
        "PUBLIC_URL",
        "HEVY_CLIENT_ID",
        "HEVY_CLIENT_SECRET",
        "TOKEN_ENCRYPTION_KEY",
    ],
)
@pytest.mark.parametrize("value", [None, "", " \t\n"])
def test_a_deployment_without_a_required_setting_refuses_to_start(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str | None
) -> None:
    monkeypatch.delenv(name)
    if value is not None:
        monkeypatch.setenv(name, value)
    # A blank one can be refused by its own check first.
    expected = f"{name} must" if value else f"{name} must be set"
    with pytest.raises(ValidationError, match=expected):
        Settings()


@pytest.mark.usefixtures("deployment")
def test_a_deployment_without_a_client_id_never_starts_with_the_stand_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert isinstance(create_app().state.hevy, HevyOAuthClient)
    monkeypatch.delenv("HEVY_CLIENT_ID")
    with pytest.raises(ValidationError, match="HEVY_CLIENT_ID must be set"):
        create_app()


@pytest.mark.usefixtures("deployment")
@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_the_generated_documentation_is_served_only_locally(
    monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    assert TestClient(create_app()).get(path).status_code == 404
    for name in DEPLOYMENT:
        monkeypatch.delenv(name)
    monkeypatch.setenv("ENVIRONMENT", "local")
    assert TestClient(create_app()).get(path).status_code == 200


@pytest.mark.parametrize(
    "url",
    [
        "https://ninety.test",
        "http://192.0.2.1:8810",
        "http://localhost.evil.test",
        "ftp://localhost",
    ],
)
def test_a_local_run_with_a_public_address_refuses_to_start(
    monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "local")
    monkeypatch.setenv("PUBLIC_URL", url)
    with pytest.raises(ValidationError, match="PUBLIC_URL must"):
        Settings()


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://marker@db.test/ninety",
        "postgresql://marker@localhost/ninety?host=db.test",
        "postgresql://marker@localhost/ninety?hostaddr=192.0.2.1",
        "postgresql://marker@/ninety",
        "marker",
    ],
)
def test_a_local_run_with_a_remote_database_refuses_to_start(
    monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "local")
    monkeypatch.setenv("DATABASE_URL", url)
    with pytest.raises(ValidationError, match="DATABASE_URL must") as refusal:
        Settings()
    assert "marker" not in str(refusal.value)


@pytest.mark.parametrize("origin", ["http://localhost:8810", "http://127.0.0.1", "http://[::1]:1"])
@pytest.mark.parametrize("host", ["localhost:5445", "127.0.0.1", "[::1]", "db"])
def test_a_local_run_starts_on_this_machine_and_in_compose(
    monkeypatch: pytest.MonkeyPatch, origin: str, host: str
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "local")
    monkeypatch.setenv("PUBLIC_URL", origin)
    monkeypatch.setenv("DATABASE_URL", f"postgresql://ninety:ninety@{host}/ninety")
    assert Settings().public_url == origin


@pytest.mark.usefixtures("deployment")
@pytest.mark.parametrize(
    "url",
    [
        "http://ninety.test",
        "ninety.test",
        "https://",
        "https://ninety.test/app",
        "https://ninety.test?a=1",
        "https://user@ninety.test",
        "javascript://ninety.test",
        "https://ninety.test ",
        "https://nine ty.test",
        "https://ninety.test:notaport",
        "https://ninety.test:0",
        "https://ninety.test:65536",
        "https://ninety.test;evil",
        "https://evil.test\\.ninety.test",
        "https://ninety.test//",
        "https://-ninety.test",
        "https://ninety.test#a",
    ],
)
def test_a_public_url_that_is_not_an_https_origin_is_refused(
    monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    monkeypatch.setenv("PUBLIC_URL", url)
    with pytest.raises(ValidationError, match="PUBLIC_URL must"):
        Settings()


@pytest.mark.parametrize(
    "key",
    [
        "marker-not-base64!",
        *(b64encode(b"k" * length).decode() for length in (16, 24, 31, 33)),
        # What a lax decoder would accept: 32 bytes, with something that is not base64 among them.
        b64encode(b"k" * 32).decode() + "\n",
        "-" + b64encode(b"k" * 32).decode(),
    ],
)
def test_a_malformed_token_key_is_refused_without_printing_it(
    monkeypatch: pytest.MonkeyPatch, key: str
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "local")
    monkeypatch.setenv("TOKEN_ENCRYPTION_KEY", key)
    with pytest.raises(ValidationError, match="TOKEN_ENCRYPTION_KEY must") as refusal:
        Settings()
    assert key not in str(refusal.value)


def test_a_local_run_makes_a_token_key_of_its_own(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "local")
    assert Settings().token_encryption_key != Settings().token_encryption_key


def test_a_client_id_without_its_secret_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "local")
    monkeypatch.setenv("HEVY_CLIENT_ID", "made-up-id")
    with pytest.raises(ValidationError, match="HEVY_CLIENT_ID needs HEVY_CLIENT_SECRET"):
        Settings()


def test_a_blank_client_secret_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "local")
    monkeypatch.setenv("HEVY_CLIENT_SECRET", " \t")
    with pytest.raises(ValidationError, match="HEVY_CLIENT_SECRET must not be blank"):
        Settings()


def test_the_app_is_not_built_without_valid_settings() -> None:
    with pytest.raises(ValidationError):
        create_app()


def test_a_settings_error_never_prints_a_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "mistyped-value")
    with pytest.raises(ValidationError) as refusal:
        Settings()
    assert "mistyped-value" not in str(refusal.value)
