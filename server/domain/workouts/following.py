"""What becomes of workouts when a proposal ends. Whoever ends one calls this in the same
transaction, with the account locked: `server/domain/proposals/ending.py`."""

from collections.abc import Collection
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import Update, update
from sqlalchemy.orm import Session

from server.domain.workouts.models import Workout

NOT_QUEUED: dict[str, Any] = {"queued_at": None, "not_before": None, "attempts": 0}


def follow_decision(
    session: Session, workout_id: int, decision: Literal["applied", "rejected"]
) -> None:
    status = "counted" if decision == "applied" else "rejected"
    session.execute(
        update(Workout).where(Workout.id == workout_id).values(status=status, held=None)
    )


def let_go(session: Session, workout_id: int, now: datetime, *, by_hand: bool) -> None:
    """Its proposal became stale, which decided nothing. One that was being counted by hand still
    has the reason it was held for, and is held again; without one it was `undone`, and is again.
    Any other is judged again.

    An assistant's proposal to count one never had hold of it, so that one is not `proposed`."""
    waited = update(Workout).where(Workout.id == workout_id, Workout.status == "proposed")
    session.execute(waited.where(Workout.held.is_not(None)).values(status="held"))
    if by_hand:
        session.execute(waited.values(status="undone"))
    _judge_again(session, waited, now)


def queue_waiting(
    session: Session, account_id: int, sessions: Collection[str], now: datetime
) -> None:
    """The proposal they waited for left their tracks as they were, so they are as new."""
    _judge_again(session, _waiting(account_id, sessions), now)


def outdate_waiting(session: Session, account_id: int, sessions: Collection[str]) -> None:
    """The proposal they waited for was applied and opened these anew, after they had started."""
    session.execute(_waiting(account_id, sessions).values(held="stale"))


def _waiting(account_id: int, sessions: Collection[str]) -> Update:
    return update(Workout).where(
        Workout.account_id == account_id,
        Workout.held == "awaiting_decision",
        Workout.session.in_(sessions),
    )


def _judge_again(session: Session, workouts: Update, now: datetime) -> None:
    # Nothing of a simulated workout is stored or in Hevy. The user simulates another one. These go
    # first: `workouts` is asked again below, and does not find them any more.
    session.execute(
        workouts.where(Workout.source == "demo").values(status="held", held="stale", verdicts=[])
    )
    session.execute(workouts.values(status="queued", held=None, verdicts=[], queued_at=now))
