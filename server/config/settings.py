import os
from base64 import b64decode, b64encode
from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPOSITORY_ROOT = Path(__file__).parents[2]
REQUIRED_OUTSIDE_LOCAL = (
    "database_url",
    "public_url",
    "hevy_client_id",
    "hevy_client_secret",
    "token_encryption_key",
)
TOKEN_KEY_BYTES = 32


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

    @field_validator("hevy_client_secret")
    @classmethod
    def refuse_blank_secret(cls, secret: SecretStr | None) -> SecretStr | None:
        if secret is not None and not secret.get_secret_value().strip():
            raise ValueError("HEVY_CLIENT_SECRET must not be blank")
        return secret

    @field_validator("public_url")
    @classmethod
    def refuse_anything_but_an_origin(cls, url: str) -> str:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if (
            parts.scheme not in ("http", "https")
            or not parts.hostname
            or "@" in parts.netloc
            or url.removesuffix("/") != origin
        ):
            raise ValueError("PUBLIC_URL must be a scheme and a host, such as https://example.com")
        return origin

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

    def _is_blank(self, name: str) -> bool:
        value = getattr(self, name)
        return not (value.get_secret_value() if isinstance(value, SecretStr) else value).strip()
