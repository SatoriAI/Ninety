from base64 import b64encode

import pytest
from dotenv import dotenv_values
from pydantic import ValidationError

from server.api.app import create_app
from server.config.settings import REPOSITORY_ROOT, REQUIRED_OUTSIDE_LOCAL, Settings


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


DEPLOYMENT = {
    "ENVIRONMENT": "production",
    "DATABASE_URL": "postgresql://db.test/ninety",
    "PUBLIC_URL": "https://ninety.test/",
    "HEVY_CLIENT_ID": "made-up-id",
    "HEVY_CLIENT_SECRET": "made-up-secret",
    "TOKEN_ENCRYPTION_KEY": b64encode(b"k" * 32).decode(),
}


@pytest.fixture
def deployment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in DEPLOYMENT.items():
        monkeypatch.setenv(name, value)


@pytest.mark.usefixtures("deployment")
def test_a_deployment_starts_with_every_required_setting() -> None:
    assert Settings().public_url == "https://ninety.test"


@pytest.mark.usefixtures("deployment")
@pytest.mark.parametrize("name", REQUIRED_OUTSIDE_LOCAL)
@pytest.mark.parametrize("value", [None, "", " \t\n"])
def test_a_deployment_without_a_required_setting_refuses_to_start(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str | None
) -> None:
    monkeypatch.delenv(name.upper())
    if value is not None:
        monkeypatch.setenv(name.upper(), value)
    with pytest.raises(ValidationError, match=f"{name.upper()} must"):
        Settings()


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
    ],
)
def test_a_public_url_that_is_not_an_https_origin_is_refused(
    monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    monkeypatch.setenv("PUBLIC_URL", url)
    with pytest.raises(ValidationError, match="PUBLIC_URL must"):
        Settings()


@pytest.mark.parametrize("key", ["marker-not-base64!", b64encode(b"marker").decode()])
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
