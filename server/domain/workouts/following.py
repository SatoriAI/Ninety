"""What becomes of a workout when its proposal ends. Whoever ends one calls this in the same
transaction, with the account locked."""

from collections.abc import Collection
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import update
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


def let_go(session: Session, workout_ids: Collection[int], now: datetime) -> None:
    """Their proposals became stale, which decided nothing. One that was being counted by hand still
    has the reason it was held for, and is held again. The others are judged again.

    An assistant's proposal to count one never had hold of it, so that one is not `proposed`."""
    waited = update(Workout).where(Workout.id.in_(workout_ids), Workout.status == "proposed")
    session.execute(waited.where(Workout.held.is_not(None)).values(status="held"))
    session.execute(
        waited.where(Workout.held.is_(None)).values(status="queued", verdicts=[], queued_at=now)
    )
