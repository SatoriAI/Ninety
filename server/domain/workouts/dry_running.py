"""What a workout would do, without doing it."""

import logging
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from typing import Any

from sqlalchemy import select

from server.domain.accounts.locking import lock_account
from server.domain.hevy_routines.connected import HevyAccount
from server.domain.programs.models import Program
from server.domain.proposals.models import Proposal
from server.domain.workouts.asking import NotAnswered, ask, find_record
from server.domain.workouts.judging import judge_workout
from server.domain.workouts.models import Workout
from server.hevy import api
from server.hevy.errors import HevyError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DryRun:
    started_at: datetime
    held: str | None
    verdicts: Any
    # Was never stored. None when no track moves.
    proposal: Proposal | None


def dry_run(
    account: HevyAccount, workout_id: int | None, newest: bool, now: datetime
) -> DryRun | NotAnswered:
    """Judge a recorded workout, or the newest in Hevy, exactly as if it had just been announced, in
    a transaction that is never committed."""
    account_id = account.account_id
    with account.sessions.begin() as session:
        if session.get(Program, account_id) is None:
            return NotAnswered.NO_PROGRAM
        record = None if newest else find_record(session, account_id, workout_id)
        if record is None and not newest:
            return NotAnswered.NOT_FOUND
        hevy_id = None if record is None else record.hevy_id
    if hevy_id is None and not newest:
        # A simulated one.
        return NotAnswered.NO_WORKOUT
    workout: api.Workout | NotAnswered | None
    try:
        if hevy_id is not None:
            workout = ask(account, now, partial(account.reads.workout, workout_id=hevy_id))
        else:
            listed = ask(account, now, account.reads.newest_workouts)
            workout = (
                listed
                if isinstance(listed, NotAnswered)
                else max(listed, key=lambda one: one.start_time, default=None)
            )
    except HevyError as failure:
        logger.warning("Reading a workout failed: %s", failure)
        return NotAnswered.HEVY_UNAVAILABLE
    if isinstance(workout, NotAnswered):
        return workout
    if workout is None:
        return NotAnswered.NO_WORKOUT
    with account.sessions() as session:
        lock_account(session, account_id)
        # A record of its own, so that what was decided about the real one does not matter.
        imagined = Workout(
            account_id=account_id,
            source="demo",
            status="queued",
            verdicts=[],
            queued_at=now,
            attempts=0,
        )
        session.add(imagined)
        session.flush()
        # The account is for the index, and nothing can show it: a workout in Hevy is one user's.
        same = select(Workout.id).where(
            Workout.account_id == account_id, Workout.hevy_id == workout.id
        )
        judge_workout(session, imagined, workout, now, stands_for=session.scalar(same))
        session.flush()
        proposal = session.scalar(select(Proposal).where(Proposal.workout_id == imagined.id))
        result = DryRun(workout.start_time, imagined.held, imagined.verdicts, proposal)
        # What was loaded stays readable, and everything else is undone.
        session.expunge_all()
        session.rollback()
        return result
