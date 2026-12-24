from datetime import datetime
from typing import Any, Literal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from server.domain.accounts.models import OwnedByAccount
from server.domain.base import Base
from server.domain.programs.models import KNOWN_FAILURES, HevyWrite, RoutineFailure
from server.domain.proposals.models import Proposal
from server.domain.workouts.models import Workout

type ChangeKind = Literal[
    "workout", "count_anyway", "skip", "training_max", "preferences", "program", "undo"
]
type Actor = Literal["user", "assistant", "ninety"]


class Change(OwnedByAccount, Base):
    """One change Ninety made: the program before and after, and the calculation. It is written in
    the transaction that moves the program and never changed again."""

    __tablename__ = "changes"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('workout', 'count_anyway', 'skip', 'training_max', 'preferences', 'program',"
            " 'undo')",
            name="known_change_kind",
        ),
        CheckConstraint("applied_by IN ('user', 'assistant', 'ninety')", name="known_actor"),
        CheckConstraint("(proposal_id IS NULL) = (kind = 'undo')", name="proposal_unless_undo"),
        CheckConstraint("(undoes IS NOT NULL) = (kind = 'undo')", name="undoes_when_undo"),
        CheckConstraint(
            "num_nonnulls(state_before, preferences_before, demo_before) IN (0, 3)",
            name="program_before_is_whole",
        ),
        CheckConstraint(
            "state_before IS NOT NULL OR kind = 'program'", name="only_a_program_comes_first"
        ),
        # The account beside the ID, so that a change can only name what is its own account's.
        ForeignKeyConstraint(
            ["proposal_id", "account_id"],
            [Proposal.id, Proposal.account_id],
            name="proposal_of_the_account",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["workout_id", "account_id"],
            [Workout.id, Workout.account_id],
            name="workout_of_the_account",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["undoes", "account_id"],
            ["changes.id", "changes.account_id"],
            name="undone_of_the_account",
            ondelete="CASCADE",
        ),
        # What the rows that belong to a change reference, so that none names another account's.
        UniqueConstraint("id", "account_id"),
        Index("ix_changes_newest", "account_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    kind: Mapped[ChangeKind] = mapped_column(String)
    applied_by: Mapped[Actor] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Unique: a proposal is accepted once.
    proposal_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    workout_id: Mapped[int | None] = mapped_column(BigInteger)
    # Unique: a change is undone once.
    undoes: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    # As in `proposals`, and for the program that an undo puts back.
    state_before: Mapped[Any | None] = mapped_column(JSONB(none_as_null=True))
    preferences_before: Mapped[Any | None] = mapped_column(JSONB(none_as_null=True))
    demo_before: Mapped[bool | None]
    # By session: the plan Hevy last took from Ninety, at the moment of the change.
    routines_before: Mapped[Any] = mapped_column(JSONB)
    result: Mapped[Any] = mapped_column(JSONB)
    preferences_after: Mapped[Any] = mapped_column(JSONB)
    demo_after: Mapped[bool]


class ChangeRoutine(OwnedByAccount, Base):
    """One routine of a change and what became of its write."""

    __tablename__ = "change_routines"
    __table_args__ = (
        ForeignKeyConstraint(
            ["change_id", "account_id"], ["changes.id", "changes.account_id"], ondelete="CASCADE"
        ),
        CheckConstraint("hevy IN ('written', 'pending', 'failed')", name="known_hevy_write"),
        CheckConstraint(f"failure IN ({KNOWN_FAILURES})", name="known_failure"),
        CheckConstraint("(failure IS NOT NULL) = (hevy = 'failed')", name="failure_when_failed"),
        CheckConstraint(
            "num_nonnulls(written_at, created) = CASE WHEN hevy = 'written' THEN 2 ELSE 0 END",
            name="result_when_written",
        ),
        CheckConstraint(
            "(pending_since IS NOT NULL) = (hevy = 'pending')", name="since_when_pending"
        ),
        CheckConstraint(
            "(read_at IS NULL) = (differed IS NULL) AND (replaced IS NULL OR read_at IS NOT NULL)",
            name="read_before_replaced",
        ),
        CheckConstraint("hevy <> 'written' OR read_at IS NOT NULL", name="read_before_written"),
        CheckConstraint("held_before IS NULL OR read_at IS NOT NULL", name="read_before_held"),
        CheckConstraint("NOT may_have_written OR read_at IS NOT NULL", name="read_before_sent"),
        # The worker looks for them every few seconds.
        Index(
            "ix_change_routines_pending",
            "account_id",
            "session",
            postgresql_where="hevy = 'pending'",
        ),
    )

    change_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    session: Mapped[str] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(BigInteger)
    hevy: Mapped[HevyWrite] = mapped_column(String)
    failure: Mapped[RoutineFailure | None] = mapped_column(String)
    # The server stops trying 24 hours after it.
    pending_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When a write was last begun.
    tried_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    written_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created: Mapped[bool | None]
    # True from right before a write is sent until Hevy has refused it. After silence nobody knows.
    may_have_written: Mapped[bool]
    # The whole routine as Hevy held it before the first write of this change that can have arrived.
    # An undo writes it back. Null when there was none.
    held_before: Mapped[Any | None] = mapped_column(JSONB(none_as_null=True))
    # The same as Hevy held it before the last write was sent, which replaces all of it: a
    # `Routine` of `server/hevy/api.py`, as it writes itself. Null when there was none.
    replaced: Mapped[Any | None] = mapped_column(JSONB(none_as_null=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Whether that was something else than what Ninety had written.
    differed: Mapped[bool | None]
