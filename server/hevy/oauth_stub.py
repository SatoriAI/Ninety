"""Hevy's side of signing in, played in memory for tests and for a local run without Hevy."""

import secrets
from datetime import timedelta
from urllib.parse import urlencode

from pydantic import SecretStr

from server.hevy.errors import HevyError
from server.hevy.oauth import Grant, HevyTokens


class HevyOAuthStub:
    def __init__(self, consent_page: str) -> None:
        self._consent_page = consent_page
        self._codes: dict[str, str] = {}

    def consent_url(self, state: str) -> str:
        return f"{self._consent_page}?{urlencode({'state': state})}"

    def approve(self, hevy_user_id: str) -> str:
        """What the user does on the consent page. Returns the code Hevy sends them back with."""
        code = f"stub-code-{secrets.token_urlsafe(8)}"
        self._codes[code] = hevy_user_id
        return code

    def exchange(self, code: str) -> Grant:
        # Like Hevy's, a code works once.
        hevy_user_id = self._codes.pop(code, None)
        if hevy_user_id is None:
            raise HevyError("The stub does not know this code")
        return Grant(
            hevy_user_id=hevy_user_id,
            tokens=HevyTokens(
                access=SecretStr(f"stub-access-{secrets.token_urlsafe(8)}"),
                refresh=SecretStr(f"stub-refresh-{secrets.token_urlsafe(8)}"),
            ),
            expires_in=timedelta(hours=1),
        )
