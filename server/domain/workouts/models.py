from datetime import datetime
from typing import Any, Literal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from server.domain.accounts.models import OwnedByAccount
from server.domain.base import Base
from server.domain.hevy_routines.models import SESSIONS

type WorkoutSource = Literal["hevy", "demo"]
type WorkoutStatus = Literal[
    "queued", "held", "proposed", "counted", "rejected", "undone", "failed"
]


class Workout(OwnedByAccount, Base):
    """What Ninety decided about one finished workout. The workout itself stays in Hevy: no exercise
    and no set of it is stored. The proposal it led to names it, and not the other way round.

    A `queued` one is also the job of judging it."""

    __tablename__ = "workouts"
    __table_args__ = (
        # What makes any number of deliveries of one workout one record.
        UniqueConstraint("account_id", "hevy_id", name="one_record_per_workout"),
        # What a proposal references, so that it can only name a workout of its own account.
        UniqueConstraint("id", "account_id", name="workout_with_account"),
        CheckConstraint("source IN ('hevy', 'demo')", name="known_source"),
        CheckConstraint("(source = 'hevy') = (hevy_id IS NOT NULL)", name="hevy_id_when_from_hevy"),
        CheckConstraint("hevy_id ~ '^[A-Za-z0-9_-]{1,64}$'", name="workout_id_fits_a_path"),
        CheckConstraint(
            "status IN ('queued', 'held', 'proposed', 'counted', 'rejected', 'undone', 'failed')",
            name="known_workout_status",
        ),
        CheckConstraint(
            "held IN ('not_ninety', 'stale', 'partial', 'off_plan', 'missed_reps', 'paused',"
            " 'awaiting_decision', 'no_program')",
            name="known_held",
        ),
        CheckConstraint(
            "CASE status WHEN 'held' THEN held IS NOT NULL WHEN 'proposed' THEN true"
            " ELSE held IS NULL END",
            name="reason_when_held",
        ),
        CheckConstraint(
            "started_at IS NOT NULL OR status IN ('queued', 'failed')", name="start_once_read"
        ),
        CheckConstraint(f"session IN ({SESSIONS})", name="known_session"),
        # A list of flat objects with the fields of a verdict, each text or null. A track has no
        # digit, the outcome and the reason are closed sets, so only the engine's own line can hold
        # a figure. The type is asked first: a comparison of two types is neither true nor false,
        # and would let the value through.
        CheckConstraint(
            "jsonb_typeof(verdicts) = 'array'"
            """ AND NOT jsonb_path_exists(verdicts, '$[*] ? (@.type() != "object")')"""
            " AND NOT jsonb_path_exists(verdicts, '$[*].keyvalue() ? (!("
            '(@.value.type() == "null" && (@.key == "outcome" || @.key == "held"'
            ' || @.key == "explanation"))'
            ' || (@.value.type() == "string" && (@.key == "explanation"'
            ' || (@.key == "track" && @.value like_regex "^[a-z_]+$")'
            ' || (@.key == "outcome" && (@.value == "complete" || @.value == "complete_missed"'
            ' || @.value == "skipped"))'
            ' || (@.key == "held" && (@.value == "not_ninety" || @.value == "stale"'
            ' || @.value == "partial" || @.value == "off_plan" || @.value == "missed_reps"))'
            "))))')",
            name="only_verdicts",
        ),
        CheckConstraint("(queued_at IS NOT NULL) = (status = 'queued')", name="time_when_queued"),
        CheckConstraint(
            "status = 'queued' OR (not_before IS NULL AND attempts = 0)", name="waits_when_queued"
        ),
        Index("ix_workouts_queued", "id", postgresql_where="status = 'queued'"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    source: Mapped[WorkoutSource] = mapped_column(String)
    hevy_id: Mapped[str | None]
    # Null until Hevy was read once: a delivery only names the workout.
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[WorkoutStatus] = mapped_column(String)
    # Kept while a proposal to count it by hand waits, for when that one decides nothing.
    held: Mapped[str | None]
    # The program's session whose routine it was started from. Counting it by hand needs the tracks
    # of that session, and asks Hevy nothing.
    session: Mapped[str | None]
    # The engine's JSON form of each `Verdict`, one per track that was judged.
    verdicts: Mapped[Any] = mapped_column(JSONB)
    # When Ninety was first told of it, which says how long a record nobody needs is kept.
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # Since when it waits to be judged. The other two are the queue's as well.
    queued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    not_before: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int]
