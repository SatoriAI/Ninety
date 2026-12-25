"""What Ninety decided about finished workouts."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from server.api.schemas.proposals import Effect, Verdict


class WorkoutSource(StrEnum):
    HEVY = "hevy"
    DEMO = "demo"


class WorkoutStatus(StrEnum):
    QUEUED = "queued"
    HELD = "held"
    PROPOSED = "proposed"
    COUNTED = "counted"
    REJECTED = "rejected"
    UNDONE = "undone"
    FAILED = "failed"


class WorkoutHeld(StrEnum):
    NOT_NINETY = "not_ninety"
    STALE = "stale"
    PARTIAL = "partial"
    OFF_PLAN = "off_plan"
    MISSED_REPS = "missed_reps"
    PAUSED = "paused"
    AWAITING_DECISION = "awaiting_decision"
    NO_PROGRAM = "no_program"


class SimulatedResult(StrEnum):
    AS_PLANNED = "as_planned"
    MISSED_REPS = "missed_reps"
    PARTIAL = "partial"


class Workout(BaseModel):
    """What Ninety decided about one finished workout. The workout itself stays in Hevy:
    this holds no exercise and no set."""

    id: Annotated[str, Field(description="Ninety's own ID, not Hevy's.")]
    source: WorkoutSource
    started_at: Annotated[
        datetime | None,
        Field(description="`null` until the workout was read from Hevy once."),
    ]
    status: Annotated[
        WorkoutStatus,
        Field(
            description="`queued`: waiting to be judged. `held`: it moved no track. `proposed`: a"
            " proposal of origin `workout` or `user` for it waits. `counted`: its "
            "proposal was applied. `rejected`, `undone`: its proposal was rejected, "
            "its change undone. `failed`: it could not be read from Hevy. A proposal "
            "that becomes `stale`, as `Proposal.status` says, decided nothing: a "
            "workout that was being counted by hand is `held` again with the reason "
            "it had, or `undone` again, and a workout that had moved a track is "
            "`queued` and judged again without being asked for. A workout held as "
            "`awaiting_decision` is judged again the same way once the proposal it "
            "waited for is accepted, is rejected or becomes `stale`. An assistant's "
            "proposal to count a workout does not change the status: the workout "
            "stays `held` or `undone`, and countable by the user, until that proposal"
            " is accepted."
        ),
    ]
    held: Annotated[
        WorkoutHeld | None,
        Field(
            description="Why it moved no track. The engine's reasons, and the server's: `paused`, "
            "`awaiting_decision` (a pending proposal held its track) and `no_program`."
        ),
    ]
    verdicts: Annotated[list[Verdict], Field(description="One per track that was judged.")]
    proposal_id: Annotated[
        str | None,
        Field(description="The pending or applied proposal of origin `workout` or `user` for it."),
    ]
    can_count: Annotated[
        bool,
        Field(
            description="Whether `propose_count_anyway` would take it: it is held as `partial`, "
            "`off_plan` or `not_ninety`, or it is `undone` after it was counted by "
            "hand, and a track it can be counted for is free and was opened before "
            "the workout started. After an undo, a track that the undone change moved"
            " counts as opened when it was before that change, as long as it stands "
            "where it stood then: the same cycle, week and training max. False for a "
            "workout that is `stale` and for one held as `awaiting_decision`. "
            "Accepting a change opens anew every track whose routine the change "
            "plans, at the time of acceptance and again when the routine is written; "
            "a track it does not plan is not opened anew. So a workout that waited on"
            " a planned track is `stale` after the acceptance and cannot be counted, "
            "and one that waited on a track the change held but did not plan is "
            "judged like a new one."
        ),
    ]
    can_recalculate: Annotated[
        bool, Field(description="Whether `recalculate` would judge it again.")
    ]


class WorkoutPage(BaseModel):
    items: Annotated[list[Workout], Field(description="Newest first, by Ninety's own ID.")]
    next_cursor: Annotated[str | None, Field(description="`null` on the last page.")]


class CountRequest(BaseModel):
    track: Annotated[
        str,
        Field(
            description="The track to move. For a workout started from a Ninety routine it is a "
            "track of that routine."
        ),
    ]
    outcome: Literal["complete", "complete_missed"]


class RecalculationRequest(BaseModel):
    workout_id: Annotated[
        str | None,
        Field(
            description="A workout Ninety has recorded, to judge again. `null` asks Hevy for every "
            "workout Ninety has not judged: only those started after the program was "
            "created, and the 10 newest of them at most."
        ),
    ]


class Recalculation(BaseModel):
    workouts: Annotated[
        list[Workout],
        Field(description="Every workout that was judged, oldest first. Empty when Hevy had none."),
    ]


class DryRunRequest(BaseModel):
    workout_id: Annotated[
        str | None,
        Field(
            description="A workout Ninety has recorded. `null` takes the newest workout in Hevy "
            "that Ninety can read, judged or not."
        ),
    ]


class DryRun(BaseModel):
    """What a workout would do, judged against the program as it stands. Nothing about it is
    stored and it cannot be accepted."""

    started_at: datetime
    held: WorkoutHeld | None
    effect: Effect


class SimulationRequest(BaseModel):
    track: str
    result: Annotated[
        SimulatedResult,
        Field(
            description="`as_planned`: every main set with its prescribed reps. `missed_reps`: the "
            "last main set one rep short. `partial`: the last main set left out."
        ),
    ]
