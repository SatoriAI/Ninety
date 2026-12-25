import logging
import traceback
from base64 import b64encode
from collections.abc import Callable
from urllib.parse import unquote

import pytest
from alembic import command
from alembic.config import Config
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import make_url

from server.api.app import create_app
from server.config.addresses import DATABASE, matched
from server.config.settings import REPOSITORY_ROOT, Settings
from server.domain.database import session_factory
from server.hevy.oauth import HevyOAuthClient
from server.tests.conftest import ALEMBIC_INI, DEPLOYMENT
from server.worker import clean_up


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
        "postgresql://marker@localhost.db.test/ninety",
        "postgresql://marker@localhost/ninety?host=db.test",
        "postgresql://marker@localhost/ninety?hostaddr=192.0.2.1",
        "postgresql://marker@localhost/ninety?service=marker",
        # The driver joins the parameters into one text, in which this key names a host.
        "postgresql://marker@localhost/ninety?host%3Ddb.test%20application_name=x",
        "postgresql://marker@localhost,db.test/ninety",
        "postgresql://marker@/ninety",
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


@pytest.mark.parametrize("name", ["PGHOST", "PGHOSTADDR", "PGSERVICE"])
def test_a_local_run_refuses_a_variable_that_redirects_the_driver(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "local")
    monkeypatch.setenv(name, "marker")
    with pytest.raises(ValidationError, match=f"{name} must not be set") as refusal:
        Settings()
    assert "marker" not in str(refusal.value)


UNREADABLE = {
    "password with @": "postgresql://app:first@marker@db.test:5432/ninety",
    "password with @ and :": "postgresql://app:first@rest:marker@db.test:5432/ninety",
    "password with /": "postgresql://app:12/marker@db.test:5432/ninety",
    "password with ?": "postgresql://app:12?marker@db.test:5432/ninety",
    "password with #": "postgresql://app:12#marker@db.test:5432/ninety",
    "password with a space": "postgresql://app:12 marker@db.test:5432/ninety",
    "host": "postgresql://app:made-up@marker!host:5432/ninety",
    "bracketed host": "postgresql://app:made-up@[marker/ninety",
    "port": "postgresql://app:made-up@db.test:marker/ninety",
    "port in the query": "postgresql://app:made-up@db.test/ninety?port=marker",
    "hosts in the query": "postgresql://app:made-up@db.test/ninety?host=a:marker&host=b:marker",
    "timeout": "postgresql://app:made-up@db.test/ninety?connect_timeout=marker",
    "ssl mode": "postgresql://app:made-up@db.test/ninety?sslmode=marker",
    "plugin": "postgresql://app:made-up@db.test/ninety?plugin=marker",
    "database": "postgresql://app:made-up@db.test/ninety@marker",
    "scheme": "marker://app:made-up@db.test/ninety",
    "driver": "postgresql+marker://app:made-up@db.test/ninety",
    "no address": "marker",
}
# Everything that starts from the settings and connects.
ENTRY_POINTS: dict[str, Callable[[], object]] = {
    "settings": Settings,
    "app": create_app,
    "clean-up": clean_up.main,
    "migrations": lambda: command.current(Config(ALEMBIC_INI)),
}


def assert_nothing_shows(marker: str, error: BaseException, log: str) -> None:
    chain: list[BaseException] = [error]
    for link in chain:
        chain += [next_ for next_ in (link.__cause__, link.__context__) if next_ is not None]
    # `format_exception` is what the interpreter prints for an error that ends the process.
    shown = [*traceback.format_exception(error), log, *(f"{link} {link!r}" for link in chain)]
    assert marker not in "".join(shown)


@pytest.mark.usefixtures("deployment")
@pytest.mark.parametrize("environment", ["local", "staging", "production"])
@pytest.mark.parametrize("entry_point", ENTRY_POINTS)
@pytest.mark.parametrize("part", UNREADABLE)
def test_an_unreadable_database_url_is_refused_without_printing_any_of_it(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    environment: str,
    entry_point: str,
    part: str,
) -> None:
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("ENVIRONMENT", environment)
    monkeypatch.setenv(
        "PUBLIC_URL", "http://localhost" if environment == "local" else "https://a.b"
    )
    monkeypatch.setenv("DATABASE_URL", UNREADABLE[part])
    with pytest.raises(ValidationError, match="DATABASE_URL must be postgresql://") as refusal:
        ENTRY_POINTS[entry_point]()
    assert_nothing_shows("marker", refusal.value, caplog.text)


@pytest.mark.usefixtures("deployment")
@pytest.mark.parametrize("environment", ["local", "staging", "production"])
@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("PUBLIC_URL", "https://app:marker@ninety.test"),
        ("PUBLIC_URL", "https://ninety.test:marker"),
        ("TOKEN_ENCRYPTION_KEY", "marker"),
        ("TOKEN_ENCRYPTION_KEY", "marker\u00e9"),
        ("BEHIND_PROXY", "marker"),
        ("MCP_CLIENT_HOSTS", "marker.test/path"),
    ],
)
def test_no_other_refused_setting_is_printed(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    environment: str,
    name: str,
    value: str,
) -> None:
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("ENVIRONMENT", environment)
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError) as refusal:
        create_app()
    assert_nothing_shows("marker", refusal.value, caplog.text)


@pytest.mark.usefixtures("deployment")
@pytest.mark.parametrize(
    "url",
    [
        "postgresql://app:p%40ss%2Fw:rd!$&'()*+,;=[]~@db-1.my_net.test:5432/ninety?sslmode=require",
        "postgresql+psycopg://app@[2001:db8::1]/ninety?connect_timeout=5&channel_binding=prefer",
    ],
)
def test_a_readable_database_url_means_the_same_to_the_driver(
    monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", url)
    ours = matched(DATABASE, Settings().database_url.get_secret_value())
    theirs = make_url(url)
    assert ours is not None
    assert ours["host"].strip("[]") == theirs.host
    assert unquote(ours["password"] or "") == (theirs.password or "")
    session_factory(Settings()).kw["bind"].dispose()


@pytest.mark.usefixtures("deployment")
def test_a_public_url_is_kept_in_lower_case(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PUBLIC_URL", "HTTPS://Ninety.Test")
    assert Settings().public_url == "https://ninety.test"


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
        "https://ninety.test:00443",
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


@pytest.mark.usefixtures("deployment")
def test_the_hosts_of_assistants_are_names_between_commas(monkeypatch: pytest.MonkeyPatch) -> None:
    assert Settings().mcp_client_hosts == frozenset()
    monkeypatch.setenv("MCP_CLIENT_HOSTS", "claude.test, chatgpt.test,192.0.2.1")
    assert Settings().mcp_client_hosts == {"claude.test", "chatgpt.test", "192.0.2.1"}


@pytest.mark.usefixtures("deployment")
@pytest.mark.parametrize(
    "hosts",
    [
        "Claude.test",
        "https://claude.test",
        "claude.test/",
        "claude.test:443",
        "claude.test.",
        "*.claude.test",
        "claude.test,",
        "claude.test,,chatgpt.test",
        "claude.test chatgpt.test",
        "[::1]",
        "127.1",
        '["claude.test"]',
    ],
)
def test_a_listed_host_that_no_client_id_could_ever_equal_is_refused(
    monkeypatch: pytest.MonkeyPatch, hosts: str
) -> None:
    monkeypatch.setenv("MCP_CLIENT_HOSTS", hosts)
    with pytest.raises(ValidationError, match="MCP_CLIENT_HOSTS must be host names"):
        Settings()
