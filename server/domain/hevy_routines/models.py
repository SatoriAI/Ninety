from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from server.domain.accounts.models import OwnedByAccount
from server.domain.base import Base


class HevyFolder(OwnedByAccount, Base):
    """The folder Ninety created in Hevy, or the attempt to create it."""

    __tablename__ = "hevy_folders"
    __table_args__ = (
        CheckConstraint("num_nonnulls(hevy_id, attempted_at) <= 1", name="attempt_until_known"),
    )

    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    hevy_id: Mapped[int | None] = mapped_column(BigInteger)
    # Written before Hevy is asked to create it, and gone once Hevy said what became of that. While
    # it is there, Hevy may hold a folder whose ID nobody was told.
    attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class HevyRoutine(OwnedByAccount, Base):
    """A routine Ninety created in Hevy, or the attempt to create it. This table is the only thing
    that makes a routine Ninety's."""

    __tablename__ = "hevy_routines"
    __table_args__ = (
        UniqueConstraint("account_id", "hevy_id", name="one_session_per_routine"),
        CheckConstraint("num_nonnulls(hevy_id, attempted_at) <= 1", name="attempt_until_known"),
        CheckConstraint("named_at IS NULL OR hevy_id IS NOT NULL", name="named_when_known"),
    )

    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    # The program's session that the routine is.
    session: Mapped[str] = mapped_column(primary_key=True)
    hevy_id: Mapped[str | None]
    # In the title until the ID is known, to find the routine by when Hevy's answer is lost.
    code: Mapped[str]
    attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When Hevy first took it under its own name, without the code.
    named_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class HevyCopy(OwnedByAccount, Base):
    """All routines and folders of an account as they were before Ninety first wrote to it."""

    __tablename__ = "hevy_copies"

    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Lists of `Routine` and `RoutineFolder` in `server/hevy/api.py`, as they write themselves.
    routines: Mapped[Any] = mapped_column(JSONB)
    folders: Mapped[Any] = mapped_column(JSONB)


class HevyExercise(OwnedByAccount, Base):
    """Which exercise of Hevy a lift is, once it was found by its title."""

    __tablename__ = "hevy_exercises"

    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    lift: Mapped[str] = mapped_column(primary_key=True)
    template_id: Mapped[str]
