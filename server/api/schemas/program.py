"""The user's program and what Hevy holds of it."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field

from server.api.schemas.programs import Preferences, RoutinePlan, TrackPosition


class HevyWrite(StrEnum):
    WRITTEN = "written"
    PENDING = "pending"
    FAILED = "failed"


class RoutineFailure(StrEnum):
    HEVY_ROUTINE_LIMIT = "hevy_routine_limit"
    HEVY_NOT_CONNECTED = "hevy_not_connected"
    HEVY_REFUSED = "hevy_refused"
    HEVY_UNAVAILABLE = "hevy_unavailable"
    TAKEN_OVER = "taken_over"
    NOT_WRITTEN_BY_NINETY = "not_written_by_ninety"


class ProgramStanding(BaseModel):
    """One position for the whole program, for display only: that of the track furthest
    behind. `Cycle 1, week 1: 3 of 4 lifts done`."""

    cycle: int
    week: int
    tracks_ahead: int
    tracks: int


class ProgramTrack(TrackPosition):
    """A track of the user's program."""

    pending_proposal_id: Annotated[
        str | None,
        Field(
            description="The proposal of origin `workout` or `user` that holds this track. Until "
            "it is decided the track cannot be proposed for again and its workouts are held. An "
            "assistant's proposal holds no track and is not named here."
        ),
    ]


class ProgramRoutine(RoutinePlan):
    """A routine of the user's program: the plan, and whether Hevy holds it yet."""

    hevy: Annotated[
        HevyWrite,
        Field(
            description="`written`: Hevy holds this plan or, after an undo, what the record of the "
            "undone change kept of the routine. `pending`: Hevy did not answer and the server is "
            "still writing; it stops after 24 hours. `failed`: the write ended without "
            "Hevy holding the plan, and `failure` says why."
        ),
    ]
    failure: Annotated[
        RoutineFailure | None,
        Field(
            description="Why the write failed; `null` unless `hevy` is `failed`. "
            "`hevy_routine_limit`: the routine had to be created and a free Hevy "
            "account holds four; remove one in Hevy. `hevy_not_connected`: Hevy no "
            "longer accepts the stored tokens; sign in again. `hevy_refused`: Hevy "
            "refused the write, or answered in a form Ninety cannot read. "
            "`not_written_by_ninety`: Ninety itself declined to write it, because "
            "Hevy has no single built-in exercise for one of the lifts, or because a "
            "routine or folder in Hevy is in a state Ninety will not touch, as when "
            "it cannot tell which one is its own. `taken_over` is said of a change "
            "and never here. `hevy_unavailable`: Hevy did not answer for 24 hours, or"
            " every try in that time was one that Ninety itself refused to send. The "
            "change that owes the routine is finished by sending its operation again,"
            " as `RoutineWrite` says."
        ),
    ]
    written_at: Annotated[datetime | None, Field(description="When Hevy last took a plan for it.")]
    change_id: Annotated[
        str,
        Field(
            description="The change that owes this routine: the newest that planned it. Sending "
            "that change's operation again is how a `failed` routine is finished."
        ),
    ]


class Program(BaseModel):
    """The user's program."""

    program: str
    revision: int
    demo: Annotated[
        bool,
        Field(
            description="True for a program made from sample training maxes. Only such a program "
            "takes simulated workouts."
        ),
    ]
    preferences: Preferences
    standing: ProgramStanding
    next_session: Annotated[str, Field(description="The session of the track furthest behind.")]
    tracks: list[ProgramTrack]
    routines: Annotated[list[ProgramRoutine], Field(description="In day order.")]
