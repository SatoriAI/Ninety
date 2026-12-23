"""Where each track stands, and what a finished workout says."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from ninety_engine.program import LiftSlug, SessionSlug, TrackSlug
from ninety_engine.weights import Explained, Weight


class Outcome(Enum):
    COMPLETE = "complete"
    COMPLETE_MISSED = "complete_missed"
    SKIPPED = "skipped"


@dataclass(frozen=True)
class QuotedSet:
    """A logged set an explanation quotes: `2 of 3 reps at 85 kg`. The weight is kept as
    logged, in kilograms, and converted only in the text (section 7.5). `position` is the
    main set it was matched to, counted from 1."""

    position: int
    weight: Weight
    reps: int
    prescribed_reps: int


@dataclass(frozen=True)
class WeekResult:
    """A judged week the track has left in this cycle. `amrap` is the last matched main set
    when it was prescribed as AMRAP; `missed` is the first main set short of its reps. A week
    counted by hand, skipped, or cleared by a manual training max change has neither."""

    week: int
    outcome: Outcome
    amrap: QuotedSet | None = None
    missed: QuotedSet | None = None


@dataclass(frozen=True)
class TrackState:
    """`cycle`, `stage` and `week` count from 1 and name the session the track does next.
    `training_max` carries the line of its last change (section 9.2). A workout counts only
    if it started after `opened_at`, which must be timezone-aware (section 8.6)."""

    track: TrackSlug
    training_max: Explained
    cycle: int
    stage: int
    week: int
    results: tuple[WeekResult, ...]
    opened_at: datetime
    first_stage_tm: Weight


@dataclass(frozen=True)
class ProgramState:
    """One entry per track of the program, in any order and found by slug. `program` and
    `revision` name the definition the state was written under."""

    program: str
    revision: int
    tracks: tuple[TrackState, ...]

    def track(self, slug: TrackSlug) -> TrackState:
        for track in self.tracks:
            if track.track == slug:
                return track
        raise ValueError(f"The state has no track {slug!r}")


class SetKind(Enum):
    NORMAL = "normal"
    WARMUP = "warmup"
    FAILURE = "failure"
    DROPSET = "dropset"


@dataclass(frozen=True)
class LoggedSet:
    weight: Weight | None
    reps: int | None
    kind: SetKind = SetKind.NORMAL


@dataclass(frozen=True)
class LoggedExercise:
    """Every set of one lift in workout order, across all its entries in the workout."""

    lift: LiftSlug
    sets: tuple[LoggedSet, ...]


@dataclass(frozen=True)
class WorkoutResult:
    """A finished workout. `session` is the session whose routine it was started from, or
    `None` when it was started from anything else."""

    session: SessionSlug | None
    started_at: datetime
    exercises: tuple[LoggedExercise, ...]
