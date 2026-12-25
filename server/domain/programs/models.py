from datetime import datetime
from typing import Any, Literal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    String,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from server.domain.accounts.models import OwnedByAccount
from server.domain.base import Base

type HevyWrite = Literal["written", "pending", "failed"]
type RoutineFailure = Literal[
    "hevy_routine_limit",
    "hevy_not_connected",
    "hevy_refused",
    "hevy_unavailable",
    "taken_over",
    "not_written_by_ninety",
]
KNOWN_FAILURES = (
    "'hevy_routine_limit', 'hevy_not_connected', 'hevy_refused', 'hevy_unavailable',"
    " 'taken_over', 'not_written_by_ninety'"
)


class Program(OwnedByAccount, Base):
    """The program of an account. It is replaced and never deleted, except with the account."""

    __tablename__ = "programs"
    __table_args__ = (
        CheckConstraint("program IN ('531')", name="known_program"),
        CheckConstraint("version >= 1", name="version_from_1"),
    )

    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    # Raised by whatever writes `state` or `preferences`. A proposal names the one it was
    # calculated from.
    version: Mapped[int]
    # The engine's JSON form of a `ProgramState` and of `UserPrefs`.
    state: Mapped[Any] = mapped_column(JSONB)
    preferences: Mapped[Any] = mapped_column(JSONB)
    # Taken from the state by the database, to find the states that a new revision migrates.
    program: Mapped[str] = mapped_column(Computed("state ->> 'program'", persisted=True))
    revision: Mapped[int] = mapped_column(
        Computed("(state ->> 'revision')::integer", persisted=True)
    )
    demo: Mapped[bool]
    # Workouts from before it are never asked for.
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ProgramRoutine(OwnedByAccount, Base):
    """What Hevy holds of one routine of the program. What it should hold is planned from the
    state."""

    __tablename__ = "program_routines"
    __table_args__ = (
        CheckConstraint("hevy IN ('written', 'pending', 'failed')", name="known_hevy_write"),
        # Of a change of the same account.
        ForeignKeyConstraint(
            ["change_id", "account_id"],
            ["changes.id", "changes.account_id"],
            ondelete="CASCADE",
            name="owed_by_a_change",
        ),
        CheckConstraint(f"failure IN ({KNOWN_FAILURES})", name="known_failure"),
        CheckConstraint("(failure IS NOT NULL) = (hevy = 'failed')", name="failure_when_failed"),
        CheckConstraint("num_nonnulls(written_plan, written_at) IN (0, 2)", name="plan_with_time"),
        CheckConstraint(
            "written_routine IS NULL OR written_plan IS NOT NULL", name="routine_of_a_plan"
        ),
        CheckConstraint("hevy <> 'written' OR written_at IS NOT NULL", name="written_has_time"),
    )

    account_id: Mapped[int] = mapped_column(
        ForeignKey("programs.account_id", ondelete="CASCADE"), primary_key=True
    )
    session: Mapped[str] = mapped_column(primary_key=True)
    # The newest change that planned it.
    change_id: Mapped[int] = mapped_column(BigInteger)
    hevy: Mapped[HevyWrite] = mapped_column(String)
    failure: Mapped[RoutineFailure | None] = mapped_column(String)
    # The engine's JSON form of the `RoutinePlan` Hevy last took. Null until it took one.
    written_plan: Mapped[Any | None] = mapped_column(JSONB(none_as_null=True))
    # When an undo wrote what the user had before the undone change: that routine, a `Routine` of
    # `server/hevy/api.py`, as it writes itself. It is the user's version of `written_plan`.
    written_routine: Mapped[Any | None] = mapped_column(JSONB(none_as_null=True))
    written_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # While a write of it is going on. No other begins until that one ends, or takes far too long.
    writing_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
