"""A calculated change of the program, and everything it does."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field
from pydantic.config import JsonDict

from server.api.schemas.programs import Outcome, Preferences, RoutinePlan, TrackPosition


class ProposalStatus(StrEnum):
    PENDING = "pending"
    APPLIED = "applied"
    REJECTED = "rejected"
    STALE = "stale"


class ProposalKind(StrEnum):
    WORKOUT = "workout"
    COUNT_ANYWAY = "count_anyway"
    SKIP = "skip"
    TRAINING_MAX = "training_max"
    PREFERENCES = "preferences"
    PROGRAM = "program"


class ProposalOrigin(StrEnum):
    WORKOUT = "workout"
    USER = "user"
    ASSISTANT = "assistant"


class Held(StrEnum):
    NOT_NINETY = "not_ninety"
    STALE = "stale"
    PARTIAL = "partial"
    OFF_PLAN = "off_plan"
    MISSED_REPS = "missed_reps"


def optional(name: str) -> ConfigDict:
    """The contract does not require it yet: the client's own fixtures, typed by the contract, do
    not have it. A model without it is refused here all the same."""

    def leave_out(schema: JsonDict) -> None:
        required = schema["required"]
        assert isinstance(required, list)
        required.remove(name)

    return ConfigDict(json_schema_extra=leave_out)


class Verdict(BaseModel):
    """What happened to one track: exactly one of `outcome` (it moved) and `held` is set."""

    model_config = optional("name")

    track: str
    name: Annotated[str, Field(description="The lift's display name. Always sent.")]
    outcome: Outcome | None
    held: Held | None
    explanation: Annotated[
        str | None,
        Field(
            description="The line for a held track that has one.",
            examples=["2 of 3 main sets logged: bench press stays in week 1"],
        ),
    ]


class TrackChange(BaseModel):
    """A track before and after: its training max, its position and its week results. The
    line on the training max in `after` is the calculation of its change. A result that is
    in `after` and not in `before` is added by the change (a missed set is quoted there
    before anything is accepted); one that differs was rewritten, as a manual training max
    does to a miss; an empty `after` list is a cycle that ended."""

    track: str
    before: Annotated[TrackPosition | None, Field(description="`null` when the track is new.")]
    after: TrackPosition


class PreferencesChange(BaseModel):
    before: Preferences
    after: Preferences


class RoutineChange(BaseModel):
    """A routine before and after. `before` is the plan Ninety last wrote to Hevy, as Ninety
    stored it, not the routine read back: Hevy copies a finished workout's values into its
    routine. Writing `after` replaces the whole routine in Hevy, with what the user changed
    in it there. Undoing the change brings back its title, exercises, sets and pinned notes
    as they were just before the write; its own notes, rest times and supersets may be lost
    for good, as `RoutineWrite` says."""

    model_config = optional("replaces")

    session: str
    name: str
    before: Annotated[RoutinePlan | None, Field(description="`null` when the routine is created.")]
    after: RoutinePlan
    replaces: Annotated[
        bool,
        Field(
            description="True when the write goes over a routine that is in Hevy, with whatever "
            "the user changed in it there; false when it creates one. While a "
            "proposal waits it says what Ninety knows, and not what Hevy holds at "
            "that moment: a routine that the user deleted in Hevy is found out by the"
            " write, which creates it again. In a change it is what the write found. "
            "Always sent."
        ),
    ]


class Effect(BaseModel):
    """Everything one change does, with the calculation: the verdict on each track that was
    judged, each track and each routine that changes, before and after. A proposal, a change
    and a dry run all carry one. Lists are empty where nothing changes."""

    verdicts: list[Verdict]
    tracks: list[TrackChange]
    preferences: PreferencesChange | None
    routines: Annotated[list[RoutineChange], Field(description="Only the routines to write again.")]


class Proposal(BaseModel):
    """A change that has been calculated and not yet made. Accepting it is the only way a
    plan reaches Hevy."""

    id: str
    status: Annotated[
        ProposalStatus,
        Field(
            description="`stale` when a change that touches one of its tracks was accepted or "
            "undone, when an assistant's proposal was displaced, when it was calculated from a "
            "workout that started between the acceptance of a change and the write of its routine, "
            "which opens the track once more, or 30 days after it was made when nobody accepted or "
            "rejected it, whatever its origin: it can no longer be accepted. A change to other "
            "tracks leaves it `pending` with a new effect."
        ),
    ]
    kind: Annotated[ProposalKind, Field(description="What it would do.")]
    origin: Annotated[
        ProposalOrigin,
        Field(
            description="Who it came from: `workout` when Ninety judged a workout, `user` in the "
            "app, `assistant` through MCP. A proposal of origin `workout` or `user` holds its "
            "tracks; an assistant's holds none and becomes `stale` as soon as a workout or the "
            "user proposes for one of its tracks, or the assistant proposes for it again. An "
            "assistant may reject a proposal of origin `assistant` and no other; with "
            "`mcp_writes` on it may accept a proposal of any origin, unless `first_change` is true "
            "or the user's own first write to Hevy has yet to come."
        ),
    ]
    created_at: datetime
    decided_at: datetime | None
    workout_id: Annotated[str | None, Field(description="The workout it was calculated from.")]
    change_id: Annotated[
        str | None,
        Field(
            description="The change it became, once applied. The state of each routine in Hevy is "
            "there."
        ),
    ]
    first_change: Annotated[
        bool,
        Field(
            description="True when accepting this is the first change of the account. Ninety "
            "copies the routines the user has in Hevy before that change writes "
            "there, and it cannot be undone. It stays true once the proposal is "
            "applied. Only the user accepts it, in the app: never an assistant, "
            "and never automatic mode."
        ),
    ]
    demo: Annotated[
        bool,
        Field(
            description="True when the program is a demo program after accepting this: one made "
            "from sample training maxes, or a change of one."
        ),
    ]
    effect: Effect


class ProposalPage(BaseModel):
    items: Annotated[list[Proposal], Field(description="Newest first, by Ninety's own ID.")]
    next_cursor: Annotated[str | None, Field(description="`null` on the last page.")]
