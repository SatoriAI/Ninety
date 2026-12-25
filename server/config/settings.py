import os
from base64 import b64decode, b64encode
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from server.config.addresses import DATABASE, ORIGIN, matched
from server.domain.accounts.assistant_addresses import NotStorable, read_address

REPOSITORY_ROOT = Path(__file__).parents[2]
REQUIRED_OUTSIDE_LOCAL = (
    "database_url",
    "public_url",
    "hevy_client_id",
    "hevy_client_secret",
    "token_encryption_key",
)
TOKEN_KEY_BYTES = 32
LOOPBACK_HOSTS = ("localhost", "127.0.0.1", "[::1]")
# The last one is the database service of `docker-compose.yaml`.
LOCAL_DATABASE_HOSTS = (*LOOPBACK_HOSTS, "db")
# The Postgres driver reads these by itself, and they can send it past the host in the address.
REDIRECTING_VARIABLES = ("PGHOST", "PGHOSTADDR", "PGSERVICE")


def new_token_key() -> SecretStr:
    return SecretStr(b64encode(os.urandom(TOKEN_KEY_BYTES)).decode())


class Settings(BaseSettings):
    # A validation error prints what it was given, and that would put a secret in the log.
    model_config = SettingsConfigDict(
        env_file=REPOSITORY_ROOT / ".env",
        # An empty path would mean the working directory, and that would be served to the web.
        env_ignore_empty=True,
        extra="ignore",
        hide_input_in_errors=True,
    )

    # No default: a deployment that forgets it must stop, not run as a local machine.
    environment: Literal["local", "staging", "production"]
    database_url: SecretStr = SecretStr("postgresql://ninety:ninety@localhost:5445/ninety")
    public_url: str = "http://localhost:8810"
    # Without it a local run signs in against a stand-in for Hevy.
    hevy_client_id: str | None = None
    hevy_client_secret: SecretStr | None = None
    token_encryption_key: SecretStr = Field(default_factory=new_token_key)
    behind_proxy: bool = False
    web_app_directory: Path | None = None
    # The hosts an assistant may identify itself from. Empty, nobody connects an assistant.
    mcp_client_hosts: Annotated[frozenset[str], NoDecode] = frozenset()

    @property
    def issuer(self) -> str:
        """Who authorizes assistants. The one string for the metadata, for `iss` and for what the
        MCP endpoint says about itself: a client compares them character for character."""
        return self.public_url

    @property
    def mcp_resource(self) -> str:
        """The one resource a token is issued for."""
        return f"{self.public_url}/mcp"

    @field_validator("mcp_client_hosts", mode="before")
    @classmethod
    def split_at_commas(cls, hosts: object) -> object:
        return {host.strip() for host in hosts.split(",")} if isinstance(hosts, str) else hosts

    @field_validator("mcp_client_hosts")
    @classmethod
    def refuse_what_is_not_a_host(cls, hosts: frozenset[str]) -> frozenset[str]:
        for host in hosts:
            try:
                # As the gate reads the host of a client ID, or nothing would ever equal it.
                spelled_as_read = read_address(f"https://{host}/", "host").host == host
            except NotStorable:
                spelled_as_read = False
            if not spelled_as_read:
                raise ValueError(
                    "MCP_CLIENT_HOSTS must be host names in lower case, separated by commas"
                )
        return hosts

    @field_validator("hevy_client_secret")
    @classmethod
    def refuse_blank_secret(cls, secret: SecretStr | None) -> SecretStr | None:
        if secret is not None and not secret.get_secret_value().strip():
            raise ValueError("HEVY_CLIENT_SECRET must not be blank")
        return secret

    @field_validator("database_url")
    @classmethod
    def refuse_an_unreadable_address(cls, url: SecretStr) -> SecretStr:
        # Everything that connects reads the address from here, so nothing after this has to parse
        # one that can fail.
        if matched(DATABASE, url.get_secret_value()) is None:
            raise ValueError(
                "DATABASE_URL must be postgresql://user:password@host:port/name, with every special"
                " character of the password percent-encoded"
            )
        return url

    @field_validator("public_url")
    @classmethod
    def refuse_anything_but_an_origin(cls, url: str) -> str:
        origin = matched(ORIGIN, url.lower())
        if origin is None:
            raise ValueError("PUBLIC_URL must be a scheme and a host, such as https://example.com")
        return origin[0].removesuffix("/")

    @field_validator("token_encryption_key")
    @classmethod
    def refuse_a_malformed_key(cls, key: SecretStr) -> SecretStr:
        try:
            length = len(b64decode(key.get_secret_value(), validate=True))
        except ValueError:
            length = 0
        if length != TOKEN_KEY_BYTES:
            raise ValueError(f"TOKEN_ENCRYPTION_KEY must be {TOKEN_KEY_BYTES} bytes in base64")
        return key

    @model_validator(mode="after")
    def refuse_missing_secrets(self) -> Self:
        if self.environment == "local":
            self._refuse_a_deployment_that_says_it_is_local()
            if self.hevy_client_id and self.hevy_client_secret is None:
                raise ValueError("HEVY_CLIENT_ID needs HEVY_CLIENT_SECRET")
            return self
        missing = [
            name.upper()
            for name in REQUIRED_OUTSIDE_LOCAL
            if name not in self.model_fields_set or self._is_blank(name)
        ]
        if missing:
            raise ValueError(f"{', '.join(missing)} must be set when ENVIRONMENT is not local")
        if not self.public_url.startswith("https://"):
            raise ValueError("PUBLIC_URL must use https when ENVIRONMENT is not local")
        return self

    def _refuse_a_deployment_that_says_it_is_local(self) -> None:
        """A local run lets anybody sign in as anybody, through the stand-in for Hevy, so a
        mistyped ENVIRONMENT must not be enough to put one on the internet."""
        origin = matched(ORIGIN, self.public_url)
        if origin is None or origin["host"] not in LOOPBACK_HOSTS:
            raise ValueError("PUBLIC_URL must be a loopback address when ENVIRONMENT is local")
        database = matched(DATABASE, self.database_url.get_secret_value())
        if database is None or database["host"] not in LOCAL_DATABASE_HOSTS:
            raise ValueError(
                "DATABASE_URL must point at this machine or the compose service `db` when"
                " ENVIRONMENT is local"
            )
        redirecting = [name for name in REDIRECTING_VARIABLES if name in os.environ]
        if redirecting:
            raise ValueError(f"{', '.join(redirecting)} must not be set when ENVIRONMENT is local")

    def _is_blank(self, name: str) -> bool:
        value = getattr(self, name)
        return not (value.get_secret_value() if isinstance(value, SecretStr) else value).strip()
