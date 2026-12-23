import pytest
from dotenv import dotenv_values
from pydantic import ValidationError

from server.api.app import create_app
from server.config.settings import REPOSITORY_ROOT, Settings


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


@pytest.mark.parametrize("url", [None, "", " \t\n"])
def test_a_deployment_without_a_database_url_refuses_to_start(
    monkeypatch: pytest.MonkeyPatch, url: str | None
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "staging")
    if url is not None:
        monkeypatch.setenv("DATABASE_URL", url)
    with pytest.raises(ValidationError, match="DATABASE_URL must be set"):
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
