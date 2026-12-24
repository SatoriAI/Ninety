"""Asking Hevy for something with the access token of an account."""

import logging
from collections.abc import Callable
from datetime import datetime

from pydantic import SecretStr
from sqlalchemy.orm import Session, sessionmaker

from server.domain.accounts.hevy_access import usable_access_token
from server.domain.accounts.sealing import TokenSealer
from server.hevy.errors import HevyAccessRefused, HevyError
from server.hevy.oauth import HevyOAuth

logger = logging.getLogger(__name__)


def ask_hevy[Answer](
    sessions: sessionmaker[Session],
    hevy: HevyOAuth,
    sealer: TokenSealer,
    account_id: int,
    now: datetime,
    question: Callable[[SecretStr], Answer],
) -> Answer:
    """Call `question` with a usable access token, and once more with a new one if Hevy refuses it.
    So only for questions that Hevy has not carried out when it answers 401. Raises like
    `usable_access_token`, and what the question raises.

    A refused access token never disconnects the account: Hevy does not document what it refuses one
    for. Asking for a new one settles it, because only a refused refresh token does disconnect."""
    access = usable_access_token(sessions, hevy, sealer, account_id, now)
    try:
        return question(access)
    except HevyAccessRefused as refusal:
        logger.warning("Hevy did not accept an access token: %s", refusal)
    renewed = usable_access_token(sessions, hevy, sealer, account_id, now, refused=access)
    try:
        return question(renewed)
    except HevyAccessRefused:
        pass  # Raised below, so that the error does not keep this one in it.
    raise HevyError("Hevy refused a new access token with 401")
