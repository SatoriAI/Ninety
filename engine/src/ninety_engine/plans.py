"""What `plan` and `advance` return. Every weight arrives with its explanation."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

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

    track: str
    lift: str
    cycle: int
    stage: int
    week: int
    training_max: Explained
    sets: tuple[SetPlan, ...]
    note: tuple[str, ...]


@dataclass(frozen=True)
class RoutinePlan:
    session: str
    exercises: tuple[ExercisePlan, ...]


class Held(Enum):
    """Why a workout did not move a track (section 8.2)."""

    NOT_NINETY = "not_ninety"
    STALE = "stale"
    PARTIAL = "partial"
    OFF_PLAN = "off_plan"


@dataclass(frozen=True)
class Verdict:
    """What happened to one track: exactly one of `outcome` (it moved) and `held` is set.
    `explanation` is the not-advanced line of section 9.1 for a held track that has one; the
    line of a training max change is on the training max in the new state."""

    track: str
    outcome: Outcome | None
    held: Held | None
    explanation: str | None

    def __post_init__(self) -> None:
        if (self.outcome is None) == (self.held is None):
            raise ValueError("A verdict has either an outcome or a reason it was held")


@dataclass(frozen=True)
class Advance:
    """`plans` holds only the routines to write again. `reason` is `None` when at least one
    track moved; otherwise it says why the first track of the session, or the workout as a
    whole, did not. An unmoved state is returned unchanged."""

    state: ProgramState
    plans: tuple[RoutinePlan, ...]
    verdicts: tuple[Verdict, ...]
    reason: Held | None

    @property
    def advanced(self) -> bool:
        return self.reason is None
