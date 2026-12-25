"""The change log."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field

from server.api.schemas.program import HevyWrite, RoutineFailure
from server.api.schemas.proposals import Effect


class ChangeKind(StrEnum):
    WORKOUT = "workout"
    COUNT_ANYWAY = "count_anyway"
    SKIP = "skip"
    TRAINING_MAX = "training_max"
    PREFERENCES = "preferences"
    PROGRAM = "program"
    UNDO = "undo"


class Actor(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"
    NINETY = "ninety"


class RoutineWrite(BaseModel):
    """One routine of a change and what became of its write. The rule below is the one rule
    for `accept_proposal` and `undo_last_change`; no other text adds a condition to it.

    When it stands. A change stands as soon as Hevy has answered for anything: written the
    first routine, refused it, or created the folder. From then on the proposal is `applied`
    (or the undo is made), the program has moved, and every routine of the change ends as
    `written`, `pending` or `failed`. A refusal of the first or the only routine therefore
    gives a change with a `failed` routine, never an error with nothing recorded. A routine
    that Ninety itself declines to write ends the same way: when Hevy has no single built-in
    exercise for one of its lifts, or a routine or folder is in a state Ninety will not
    touch, the change stands with that routine `failed` and `not_written_by_ninety`. Only
    when, before anything was attempted, Hevy could not be reached or a workout that waited
    could not be judged does the operation answer 503 `hevy_unavailable` with the program
    unchanged. Nothing is ever in Hevy that no change names.

    Whose routine it is. Each routine of the program is owed by one change, the newest that
    planned it: `ProgramRoutine.change_id`. When a newer change plans the same routine, the
    routine is the newer change's to write and the older change is no longer retried for it.
    The older one keeps the entry as it ended; one that was still `pending` becomes `failed`
    with `taken_over`. A change to another track takes nothing over.

    Sending it again. Repeating the operation that made a change, `accept_proposal` with its
    `proposal_id` or `undo_last_change` with the ID in its `undoes`, always answers with
    that change, never writes a routine Hevy already holds, and tries at once every routine
    of the change that is `failed` or `pending` and is still owed by it. That is the one way
    to finish a change, and it works whatever has been accepted or undone since for other
    routines.

    What it replaces. An update replaces the whole routine in Hevy. The change record keeps
    what Ninety can read and write of the routine as it was just before the write: its
    title, its exercises, their sets and their pinned notes. Undoing the change writes that
    back. What Ninety cannot read or does not write is neither recorded nor restored: the
    routine's own notes, which Hevy does not return, rest times and supersets. Do not expect
    those to stay on a Ninety routine, after a change or after an undo. So what the user
    changed in Hevy in the title, exercises, sets or pinned notes of a Ninety routine is
    gone from Hevy after an update and comes back only by undoing that change; the rest may
    be lost for good.

    What is gone. A routine Ninety owns that is no longer in Hevy is created again in
    Ninety's folder, and the folder too when it is gone. It is still a routine Ninety
    created, so ownership is unchanged, and the change says `created`.

    Which answers of Hevy end a write, to be verified against the live API: 404 for a
    routine or the folder leads to creating it again; 403 when a routine is created is the
    limit of a free account; 401 after Hevy rejected a token refresh is
    `hevy_not_connected`; any other 4xx is `hevy_refused`. 429, 5xx and no answer end
    nothing: the routine stays `pending`, for 24 hours at most."""

    session: str
    hevy: Annotated[
        HevyWrite,
        Field(
            description="`written`: Hevy holds this plan or, after an undo, what the record of the "
            "undone change kept of the routine. `pending`: Hevy did not answer and the "
            "server is still writing; it stops after 24 hours. `failed`: the write "
            "ended without Hevy holding the plan, and `failure` says why."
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
            "it cannot tell which one is its own. `taken_over`: a newer change owes "
            "this routine now, and this one will never write it. `hevy_unavailable`: "
            "Hevy did not answer for 24 hours, or every try in that time was one that"
            " Ninety itself refused to send. The change that owes the routine is "
            "finished by sending its operation again, as `RoutineWrite` says."
        ),
    ]
    written_at: datetime | None
    created: Annotated[
        bool | None,
        Field(
            description="True when this write created the routine: for a new program, or because "
            "the routine Ninety owned was no longer in Hevy and was made again in "
            "Ninety's folder. `null` until it is written."
        ),
    ]
    differed: Annotated[
        bool | None,
        Field(
            description="True when the routine in Hevy, read just before the write, no longer held "
            "what Ninety had written (Hevy copies a finished workout's values into it, "
            "and a user can edit it). The change record keeps its title, exercises, "
            "sets and pinned notes as they were, and undoing the change writes those "
            "back and nothing else, as `RoutineWrite` says. `null` until it is written."
        ),
    ]


class Change(BaseModel):
    """One change Ninety made: the program and the routines before and after, and the
    calculation.

    An undo is a change too, of kind `undo`. Its `undoes` names the change it reverted, whose
    `undone_by` names the undo; its `proposal_id` is `null`, its `workout_id` is that of the
    reverted change, and its effect leads back to the program before that change. It is
    never undone itself. Finishing one that has a routine `failed` or `pending` is sending
    `undo_last_change` again with the ID in its `undoes`."""

    id: str
    kind: Annotated[
        ChangeKind,
        Field(description="`undo` for an undo; otherwise the kind of the proposal it came from."),
    ]
    applied_by: Annotated[
        Actor,
        Field(
            description="Who accepted or undid: `user` in the app, `assistant` through MCP, "
            "`ninety` in automatic mode, which never undoes."
        ),
    ]
    created_at: datetime
    proposal_id: Annotated[
        str | None,
        Field(description="`null` for an undo, which no proposal prepares."),
    ]
    workout_id: str | None
    effect: Effect
    routines: list[RoutineWrite]
    undoes: Annotated[
        str | None,
        Field(description="For an undo: the change it reverted."),
    ]
    undone_by: Annotated[
        str | None,
        Field(description="The undo that reverted this change."),
    ]
    can_undo: Annotated[
        bool,
        Field(
            description="True for one change at most: the newest that is not an undo and has not "
            "been undone. False for the change that first created the routines in Hevy,"
            " which has no delete."
        ),
    ]


class ChangePage(BaseModel):
    items: Annotated[list[Change], Field(description="Newest first, by Ninety's own ID.")]
    next_cursor: Annotated[str | None, Field(description="`null` on the last page.")]
