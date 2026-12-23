"""What the core returns. Every weight arrives with its explanation."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from ninety_engine.program import LiftSlug, SessionSlug, TrackSlug
from ninety_engine.state import Outcome, ProgramState
from ninety_engine.weights import Explained


class SetRole(Enum):
    WARMUP = "warmup"
    MAIN = "main"
    SUPPLEMENTAL = "supplemental"


@dataclass(frozen=True)
class SetPlan:
    """One set. `load` is rounded and in the user's unit; `reps` is a minimum when `amrap`."""

    role: SetRole
    load: Explained
    percent: int
    reps: int
    amrap: bool = False


@dataclass(frozen=True)
class ExercisePlan:
    """A track's next session. `note` is the pinned note, one line per entry (section 9)."""

    track: TrackSlug
    lift: LiftSlug
    cycle: int
    stage: int
    week: int
    training_max: Explained
    sets: tuple[SetPlan, ...]
    note: tuple[str, ...]


@dataclass(frozen=True)
class RoutinePlan:
    session: SessionSlug
    exercises: tuple[ExercisePlan, ...]


class Held(Enum):
    """Why a workout did not move a track (section 8.2). `MISSED_REPS` is used only where
    the program's `CompletionRule.missed_reps_advance` is false (D17 option b)."""

    NOT_NINETY = "not_ninety"
    STALE = "stale"
    PARTIAL = "partial"
    OFF_PLAN = "off_plan"
    MISSED_REPS = "missed_reps"


@dataclass(frozen=True)
class Verdict:
    """What happened to one track: exactly one of `outcome` (it moved) and `held` is set.
    `explanation` is the not-advanced line of section 9.1 for a held track that has one; the
    line of a training max change is on the training max in the new state."""

    track: TrackSlug
    outcome: Outcome | None
    held: Held | None
    explanation: str | None

    def __post_init__(self) -> None:
        if (self.outcome is None) == (self.held is None):
            raise ValueError("A verdict has either an outcome or a reason it was held")


@dataclass(frozen=True)
class Advance:
    """The result of judging a workout, of a skip, or of a week counted by hand.

    There is one verdict per track that was judged, in session order, and none when the
    workout was started from no session of the program. `plans` holds only the routines to
    write again. A state in which no track moved is the state that was passed in."""

    state: ProgramState
    plans: tuple[RoutinePlan, ...]
    verdicts: tuple[Verdict, ...]

    @property
    def advanced(self) -> bool:
        return any(verdict.outcome is not None for verdict in self.verdicts)

    @property
    def reason(self) -> Held | None:
        """`None` when a track moved; otherwise why the first judged track was held, or
        `not_ninety` when none was judged."""
        if self.advanced:
            return None
        return self.verdicts[0].held if self.verdicts else Held.NOT_NINETY


@dataclass(frozen=True)
class Replan:
    """The result of a change that moves no track: a training max or a unit. `plans` holds
    the routines to write again."""

    state: ProgramState
    plans: tuple[RoutinePlan, ...]
