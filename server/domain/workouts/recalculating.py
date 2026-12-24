"""Judging workouts because the user asks now. Hevy is read between two transactions."""

import logging
from datetime import datetime
from functools import partial

from sqlalchemy import select
from sqlalchemy.orm import Session

from server.domain.hevy_routines.connected import HevyAccount
from server.domain.programs.models import Program
from server.domain.proposals.proposing import mark_stale
from server.domain.workouts.asking import NotAnswered, ask, find_record
from server.domain.workouts.following import NOT_QUEUED
from server.domain.workouts.judging import judge_workout
from server.domain.workouts.models import Workout
from server.domain.workouts.queueing import add_record
from server.domain.workouts.viewing import (
    Standing,
    WorkoutView,
    can_recalculate,
    read_standing,
    view,
)
from server.hevy import api
from server.hevy.errors import HevyError

logger = logging.getLogger(__name__)

# In a listing, what Ninety was told of and has never judged.
NEVER_JUDGED = ("paused", "no_program")


def recalculate_one(
    account: HevyAccount, workout_id: int | None, now: datetime
) -> list[WorkoutView] | NotAnswered:
    """Judge a recorded workout again. Until Hevy has answered, nothing about it changes."""
    account_id = account.account_id
    with account.sessions.begin() as session:
        mark_stale(session, account_id, now)
        standing = read_standing(session, account_id)
        if standing.program is None:
            return NotAnswered.NO_PROGRAM
        record = find_record(session, account_id, workout_id)
        if record is None:
            return NotAnswered.NOT_FOUND
        if not can_recalculate(record, standing) or record.hevy_id is None:
            return NotAnswered.CLOSED
        question = partial(account.reads.workout, workout_id=record.hevy_id)
    try:
        workout = ask(account, now, question)
    except HevyError as failure:
        logger.warning("Reading a workout failed: %s", failure)
        workout = None
    if isinstance(workout, NotAnswered):
        return workout
    with account.sessions.begin() as session:
        mark_stale(session, account_id, now)
        # Held, because the clean-up deletes records without the lock of the account.
        session.execute(select(Workout.id).where(Workout.id == workout_id).with_for_update())
        record = find_record(session, account_id, workout_id)
        if record is None:
            return NotAnswered.NOT_FOUND
        # Somebody else can have asked for the same in the meantime, and theirs stands.
        if can_recalculate(record, read_standing(session, account_id)):
            if workout is None:
                record.status, record.held, record.verdicts = "failed", None, []
            else:
                judge_now(session, record, workout, now)
        return view(session, account_id, [record])


def recalculate_new(account: HevyAccount, now: datetime) -> list[WorkoutView] | NotAnswered:
    """Judge what Hevy has and Ninety has not judged: of its newest workouts, those that started
    after the program was created. Nothing older is recorded."""
    account_id = account.account_id
    with account.sessions.begin() as session:
        if session.get(Program, account_id) is None:
            return NotAnswered.NO_PROGRAM
    try:
        newest = ask(account, now, account.reads.newest_workouts)
    except HevyError as failure:
        logger.warning("Listing workouts failed: %s", failure)
        return NotAnswered.HEVY_UNAVAILABLE
    if isinstance(newest, NotAnswered):
        return newest
    with account.sessions.begin() as session:
        mark_stale(session, account_id, now)
        created_at = session.scalars(
            select(Program.created_at).where(Program.account_id == account_id)
        ).one()
        judged = []
        for workout in sorted(newest, key=lambda one: one.start_time):
            if workout.start_time <= created_at or api.PATH_ID.fullmatch(workout.id) is None:
                continue
            add_record(session, account_id, workout.id, now)
            record = session.scalar(
                select(Workout)
                .where(Workout.account_id == account_id, Workout.hevy_id == workout.id)
                .with_for_update()
            )
            # Gone when the clean-up deleted an old one just now. The next call makes another.
            if record is not None and was_never_judged(record, read_standing(session, account_id)):
                judge_now(session, record, workout, now)
                judged.append(record)
        return view(session, account_id, judged)


def was_never_judged(record: Workout, standing: Standing) -> bool:
    if record.status == "queued":
        return True
    never = record.status == "failed" or record.held in NEVER_JUDGED
    return never and can_recalculate(record, standing)


def judge_now(session: Session, record: Workout, read: api.Workout, now: datetime) -> None:
    """What the engine refuses stays in the queue, where the worker ends it."""
    record.status, record.held, record.verdicts = "queued", None, []
    for name, value in (NOT_QUEUED | {"queued_at": now}).items():
        setattr(record, name, value)
    session.flush()
    try:
        judge_workout(session, record, read, now)
    except ValueError as error:
        # Its message can quote the workout.
        logger.error("Judging a workout failed: %s", type(error).__name__)
