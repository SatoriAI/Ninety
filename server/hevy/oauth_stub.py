"""Hevy's side of signing in, played in memory for tests and for a local run without Hevy."""

import secrets
from datetime import timedelta
from urllib.parse import urlencode

from pydantic import SecretStr

from server.hevy.errors import HevyAccessRefused, HevyError
from server.hevy.oauth import Grant, HevyTokens, RefreshedTokens

ACCESS_LIFETIME = timedelta(hours=1)
REFRESH_PREFIX = "stub-refresh-"


class HevyOAuthStub:
    def __init__(self, consent_page: str) -> None:
        self._consent_page = consent_page
        self._codes: dict[str, str] = {}
        self._spent: set[str] = set()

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
        return Grant(hevy_user_id, new_tokens(), ACCESS_LIFETIME)

    def refresh(self, refresh_token: SecretStr) -> RefreshedTokens:
        # Each works once. Those of an earlier run are accepted, because the database outlives it.
        spent = refresh_token.get_secret_value()
        if not spent.startswith(REFRESH_PREFIX) or spent in self._spent:
            raise HevyAccessRefused("The stub does not accept this refresh token")
        self._spent.add(spent)
        return RefreshedTokens(new_tokens(), ACCESS_LIFETIME)


def new_tokens() -> HevyTokens:
    return HevyTokens(
        access=SecretStr(f"stub-access-{secrets.token_urlsafe(8)}"),
        refresh=SecretStr(f"{REFRESH_PREFIX}{secrets.token_urlsafe(8)}"),
    )
