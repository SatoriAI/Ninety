from pathlib import Path
from typing import Literal, Self

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPOSITORY_ROOT = Path(__file__).parents[2]
REQUIRED_OUTSIDE_LOCAL = ("database_url",)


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
    # Optional for now: nothing is processed yet, so an unchecked delivery is only recorded. It
    # joins REQUIRED_OUTSIDE_LOCAL with the OAuth routes, which cannot work without it.
    hevy_client_secret: SecretStr | None = None
    web_app_directory: Path | None = None

    @field_validator("hevy_client_secret")
    @classmethod
    def refuse_blank_secret(cls, secret: SecretStr | None) -> SecretStr | None:
        if secret is not None and not secret.get_secret_value().strip():
            raise ValueError("HEVY_CLIENT_SECRET must not be blank")
        return secret

    @model_validator(mode="after")
    def refuse_missing_secrets(self) -> Self:
        if self.environment == "local":
            return self
        missing = [
            name.upper()
            for name in REQUIRED_OUTSIDE_LOCAL
            if name not in self.model_fields_set
            or not getattr(self, name).get_secret_value().strip()
        ]
        if missing:
            raise ValueError(f"{', '.join(missing)} must be set when ENVIRONMENT is not local")
        return self
