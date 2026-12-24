"""What an operation that reads a workout from Hevy needs before and after it asks."""

import logging
from collections.abc import Callable
from datetime import datetime
from enum import Enum

from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from server.domain.accounts.hevy_access import NotConnected
from server.domain.hevy_routines.connected import HevyAccount
from server.domain.workouts.models import Workout
from server.hevy.errors import HevyUnavailable

logger = logging.getLogger(__name__)


class NotAnswered(Enum):
    NO_PROGRAM = "no_program"
    NOT_FOUND = "not_found"
    CLOSED = "closed"
    NO_WORKOUT = "no_workout"
    HEVY_NOT_CONNECTED = "hevy_not_connected"
    HEVY_UNAVAILABLE = "hevy_unavailable"


def find_record(session: Session, account_id: int, workout_id: int | None) -> Workout | None:
    return session.scalar(
        select(Workout).where(Workout.account_id == account_id, Workout.id == workout_id)
    )


def ask[Answer](
    account: HevyAccount, now: datetime, question: Callable[[SecretStr], Answer]
) -> Answer | NotAnswered:
    """`HevyError` is left to the caller, for whom it can be about one workout."""
    try:
        return account.ask(now, question)
    except NotConnected:
        return NotAnswered.HEVY_NOT_CONNECTED
    except HevyUnavailable as failure:
        logger.warning("Asking Hevy for workouts: %s", failure)
        return NotAnswered.HEVY_UNAVAILABLE
