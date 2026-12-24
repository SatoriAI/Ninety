"""Asking Hevy for something with the access token of an account."""

from collections.abc import Callable
from datetime import datetime

from pydantic import SecretStr
from sqlalchemy.orm import Session, sessionmaker

from server.domain.accounts.hevy_access import (
    mark_lost,
    read_tokens,
    refreshing_alone,
    usable_access_token,
)
from server.domain.accounts.sealing import TokenSealer
from server.hevy.errors import HevyAccessRefused, HevyUnavailable
from server.hevy.oauth import HevyOAuth


def ask_hevy[Answer](
    sessions: sessionmaker[Session],
    hevy: HevyOAuth,
    sealer: TokenSealer,
    account_id: int,
    now: datetime,
    question: Callable[[SecretStr], Answer],
) -> Answer:
    """Call `question` with a usable access token. Raises like `usable_access_token`, whichever of
    the account's tokens it is that Hevy does not accept, and what the question raises otherwise."""
    access = usable_access_token(sessions, hevy, sealer, account_id, now)
    try:
        return question(access)
    except HevyAccessRefused as refusal:
        # A refresh that began meanwhile can be why. Its tokens are stored once it is over.
        with refreshing_alone(sessions, account_id):
            with sessions.begin() as session:
                stored = read_tokens(session, sealer, account_id)
            if stored.tokens.access == access:
                mark_lost(sessions, account_id, stored, refusal, now)
            with sessions.begin() as session:
                read_tokens(session, sealer, account_id)  # Raises for a connection that is lost.
    raise HevyUnavailable("The tokens were replaced while Hevy was answering")
