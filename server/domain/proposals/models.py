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
from server.domain.workouts.models import Workout

type ProposalKind = Literal[
    "workout", "count_anyway", "skip", "training_max", "preferences", "program"
]
type ProposalOrigin = Literal["workout", "user", "assistant"]
type ProposalStatus = Literal["pending", "applied", "rejected", "stale"]


class Proposal(OwnedByAccount, Base):
    """A change that was calculated. It holds the whole of what `programs` becomes, so accepting
    it calculates nothing."""

    __tablename__ = "proposals"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('workout', 'count_anyway', 'skip', 'training_max', 'preferences', 'program')",
            name="known_proposal_kind",
        ),
        CheckConstraint("origin IN ('workout', 'user', 'assistant')", name="known_origin"),
        CheckConstraint(
            "status IN ('pending', 'applied', 'rejected', 'stale')", name="known_status"
        ),
        CheckConstraint("(origin = 'workout') = (kind = 'workout')", name="workout_origin"),
        CheckConstraint(
            "(workout_id IS NOT NULL) = (kind IN ('workout', 'count_anyway'))",
            name="workout_when_judged",
        ),
        CheckConstraint(
            "(decided_at IS NOT NULL) = (status IN ('applied', 'rejected'))",
            name="time_when_decided",
        ),
        CheckConstraint(
            "num_nonnulls(state_before, preferences_before)"
            " = CASE WHEN program_version = 0 THEN 0 ELSE 2 END",
            name="before_when_program",
        ),
        CheckConstraint(
            "program_version > 0 OR (program_version = 0 AND kind = 'program')",
            name="program_comes_first",
        ),
        # What the tracks of a proposal reference, to follow its status.
        UniqueConstraint("id", "account_id", "status"),
        # What a change references.
        UniqueConstraint("id", "account_id", name="proposal_with_account"),
        # The account beside the ID, so that a proposal can only name a workout of its own.
        ForeignKeyConstraint(
            ["workout_id", "account_id"],
            [Workout.id, Workout.account_id],
            name="workout_of_the_account",
            ondelete="CASCADE",
        ),
        Index("ix_proposals_newest", "account_id", "id"),
        # The worker looks for the ones that have expired every few seconds.
        Index("ix_proposals_pending", "expires_at", postgresql_where="status = 'pending'"),
        Index(
            "one_pending_proposal_per_workout",
            "workout_id",
            unique=True,
            postgresql_where="status = 'pending' AND origin <> 'assistant'",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    kind: Mapped[ProposalKind] = mapped_column(String)
    origin: Mapped[ProposalOrigin] = mapped_column(String)
    status: Mapped[ProposalStatus] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Ninety's own ID of the workout it was calculated from.
    workout_id: Mapped[int | None] = mapped_column(BigInteger)
    # `Program.version` it was calculated from; 0 when the account had no program. It can be
    # accepted only while the two are equal.
    program_version: Mapped[int]
    # What was asked for, in the form of the contract, so that it can be calculated again.
    asked: Mapped[Any] = mapped_column(JSONB)
    state_before: Mapped[Any | None] = mapped_column(JSONB(none_as_null=True))
    preferences_before: Mapped[Any | None] = mapped_column(JSONB(none_as_null=True))
    # By session: what Hevy held of each routine this writes. A session that is not in it had none.
    routines_before: Mapped[Any] = mapped_column(JSONB)
    # The engine's JSON form of an `Advance`: the state after, the routines to write, the verdicts.
    result: Mapped[Any] = mapped_column(JSONB)
    preferences_after: Mapped[Any] = mapped_column(JSONB)
    demo_after: Mapped[bool]

    @property
    def first_change(self) -> bool:
        """It makes the first program of the account, also once it is applied. Before that there is
        nothing an undo could go back to."""
        return self.state_before is None


class ProposalTrack(OwnedByAccount, Base):
    """A track a proposal touches. It has the status of its proposal, kept equal by the database,
    because that is what lets an index allow one pending proposal per track."""

    __tablename__ = "proposal_tracks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["proposal_id", "account_id", "status"],
            ["proposals.id", "proposals.account_id", "proposals.status"],
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        Index(
            "one_pending_proposal_per_track",
            "account_id",
            "track",
            unique=True,
            postgresql_where="status = 'pending'",
        ),
    )

    proposal_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    track: Mapped[str] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[ProposalStatus] = mapped_column(String)
