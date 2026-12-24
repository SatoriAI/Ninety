"""When a routine that waits for Hevy is tried again, as conditions of the database."""

from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, Interval, exists, func, literal, or_
from sqlalchemy.orm import aliased

from server.domain.changes.models import ChangeRoutine
from server.domain.programs.models import ProgramRoutine

# How long one write keeps every other away from the same routine, for a process that died with it.
# Longer than any write takes: each request to Hevy ends after 20 seconds.
ONE_WRITE_AT_MOST = timedelta(minutes=15)
# A routine waits as long again as it already has, within these. The first is also the time that the
# request that accepted has for its own first try, and not shorter than a rate limit of Hevy.
SHORTEST_WAIT = timedelta(minutes=5)
LONGEST_WAIT = timedelta(hours=1)
# After this only the user asks for it again.
GIVE_UP_AFTER = timedelta(hours=24)


def is_due(now: datetime) -> ColumnElement[bool]:
    last = func.coalesce(ChangeRoutine.tried_at, ChangeRoutine.pending_since)
    waited = last - ChangeRoutine.pending_since
    pause = func.least(
        func.greatest(waited, literal(SHORTEST_WAIT, Interval)), literal(LONGEST_WAIT, Interval)
    )
    return last + pause <= now


def hevy_answers(now: datetime) -> ColumnElement[bool]:
    """Unless it did not for another routine of the account a moment ago, or is being asked."""
    other = aliased(ChangeRoutine)
    return ~exists().where(
        other.account_id == ChangeRoutine.account_id,
        other.hevy == "pending",
        other.tried_at > now - SHORTEST_WAIT,
    )


def nobody_writes_it(now: datetime) -> ColumnElement[bool]:
    since = ProgramRoutine.writing_since
    return or_(since.is_(None), since <= now - ONE_WRITE_AT_MOST)
