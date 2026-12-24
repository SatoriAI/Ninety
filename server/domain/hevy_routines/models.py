from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from server.domain.accounts.models import OwnedByAccount
from server.domain.base import Base

# Of every program Ninety offers. In 5/3/1 a session and its lift have the same name.
SESSIONS = "'overhead_press', 'deadlift', 'bench_press', 'squat'"


class HevyFolder(OwnedByAccount, Base):
    """The folder Ninety created in Hevy, or the attempt to create it."""

    __tablename__ = "hevy_folders"
    __table_args__ = (
        CheckConstraint("hevy_id ~ '^(0|[1-9][0-9]*)$'", name="folder_id_in_one_form"),
        CheckConstraint("num_nonnulls(hevy_id, attempted_at) <= 1", name="attempt_until_known"),
    )

    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    hevy_id: Mapped[str | None]
    # Written before Hevy is asked to create it, and gone once Hevy said what became of that. While
    # it is there, Hevy may hold a folder whose ID nobody was told.
    attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class HevyRoutine(OwnedByAccount, Base):
    """A routine Ninety created in Hevy, or the attempt to create it. This table is the only thing
    that makes a routine Ninety's."""

    __tablename__ = "hevy_routines"
    __table_args__ = (
        UniqueConstraint("account_id", "hevy_id", name="one_session_per_routine"),
        CheckConstraint(f"session IN ({SESSIONS})", name="known_session"),
        CheckConstraint("hevy_id ~ '^[A-Za-z0-9_-]{1,64}$'", name="routine_id_fits_a_path"),
        # The alphabet of `creating.py`: nothing that looks like something else.
        CheckConstraint("code ~ '^[2-9a-hjkmnp-z]{8}$'", name="code_as_made"),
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


class HevyBefore(OwnedByAccount, Base):
    """The IDs of all routines and folders an account had before Ninety first wrote to it. None of
    them is ever Ninety's. Kept as long as the account."""

    __tablename__ = "hevy_before"
    __table_args__ = (
        CheckConstraint(
            "array_position(routine_ids, NULL) IS NULL"
            " AND array_position(folder_ids, NULL) IS NULL"
            " AND '' <> ALL (routine_ids) AND '' <> ALL (folder_ids)",
            name="no_id_missing",
        ),
        CheckConstraint(
            "array_to_string(folder_ids, ',') ~ '^((0|[1-9][0-9]*)(,(0|[1-9][0-9]*))*)?$'",
            name="folder_ids_in_one_form",
        ),
    )

    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    routine_ids: Mapped[list[str]] = mapped_column(ARRAY(String))
    folder_ids: Mapped[list[str]] = mapped_column(ARRAY(String))


class HevyCopy(OwnedByAccount, Base):
    """The same routines and folders in full, for the user to have back if something goes wrong.
    Deleted after 30 days. Nothing else reads it."""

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
    __table_args__ = (
        CheckConstraint(f"lift IN ({SESSIONS})", name="known_lift"),
        CheckConstraint("template_id <> ''", name="template_id_not_empty"),
    )

    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    lift: Mapped[str] = mapped_column(primary_key=True)
    template_id: Mapped[str]
