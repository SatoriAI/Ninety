"""A program as data. Section and decision numbers refer to `docs/RULES-531.md`."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Literal, NewType

from ninety_engine.weights import Unit, Weight

SessionSlug = NewType("SessionSlug", str)
TrackSlug = NewType("TrackSlug", str)
# Names the exercise; the server maps it to an exercise in Hevy.
LiftSlug = NewType("LiftSlug", str)


@dataclass(frozen=True)
class Prescription:
    """`times` sets of `reps` at `percent` of the training max; `amrap` makes `reps` a minimum."""

    percent: int
    reps: int
    amrap: bool = False
    times: int = 1


@dataclass(frozen=True)
class Supplemental:
    """The sets one supplemental variant adds to one week."""

    variant: str
    sets: tuple[Prescription, ...]


@dataclass(frozen=True)
class Week:
    """One session of a track. `judged=False` is a deload: reps cannot be missed there and the
    week, trained or skipped, has no say in progression."""

    main: tuple[Prescription, ...]
    warmup: tuple[Prescription, ...] = ()
    supplemental: tuple[Supplemental, ...] = ()
    judged: bool = True


@dataclass(frozen=True)
class Keep:
    """The training max is unchanged."""

    kind: Literal["keep"] = "keep"


@dataclass(frozen=True)
class AddIncrements:
    """`TM + count x the track's increment`, not floored to the grid. `count` may be negative."""

    count: int
    kind: Literal["add_increments"] = "add_increments"


@dataclass(frozen=True)
class ScaleTo:
    """`floor_tm(TM x percent / 100)`."""

    percent: int
    kind: Literal["scale_to"] = "scale_to"


@dataclass(frozen=True)
class Reestimate:
    """`floor_tm(e1RM of the missed AMRAP set x ratio)`, never above the current training max
    (D10 option a). Where section 6.2 leaves that undefined, `ScaleTo(fallback_percent)`."""

    fallback_percent: int
    kind: Literal["reestimate"] = "reestimate"


@dataclass(frozen=True)
class FromFirstStage:
    """`count` increments above the training max the track last held in its first stage."""

    count: int
    kind: Literal["from_first_stage"] = "from_first_stage"


# Every member carries its `kind`, so an encoded change names its rule and not only its fields.
type TmChange = Keep | AddIncrements | ScaleTo | Reestimate | FromFirstStage


class StageMove(Enum):
    STAY = "stay"
    NEXT = "next"
    FIRST = "first"


@dataclass(frozen=True)
class Step:
    """What one cycle result does to a track."""

    tm: TmChange
    stage: StageMove = StageMove.STAY


@dataclass(frozen=True)
class Progression:
    """Runs when a track leaves the last week of its stage, on the results of the judged weeks.
    First match wins: any miss, any skip, all complete (section 6)."""

    complete: Step
    missed: Step
    skipped: Step
    # D11 option (b): run `missed` at the miss and plan the rest of the cycle on the new TM.
    missed_applies_at_once: bool = False


@dataclass(frozen=True)
class Stage:
    """A cycle of weeks and what follows it. A track with several stages changes its set
    scheme through `Step.stage`; `StageMove.NEXT` out of the last stage is invalid."""

    weeks: tuple[Week, ...]
    progression: Progression


@dataclass(frozen=True)
class Track:
    """One progression: a lift with its own training max and position. A lift trained at two
    intensities is two tracks."""

    slug: TrackSlug
    lift: LiftSlug
    name: str
    increments: tuple[Weight, ...]
    stages: tuple[Stage, ...]


@dataclass(frozen=True)
class Session:
    """One routine, called `name`: the tracks trained together, in order. A track belongs to
    one session."""

    slug: SessionSlug
    name: str
    tracks: tuple[TrackSlug, ...]


@dataclass(frozen=True)
class TrainingMaxRule:
    """How a training max is derived from a one-rep max (section 3)."""

    # Percent of the 1RM; the first is the default (D2).
    ratios: tuple[int, ...]
    # `floor_tm` grid, one per unit; empty keeps the exact product (D4).
    grid: tuple[Weight, ...]
    # D3: the most reps an estimate accepts (`None` for any), and whether one rep is a tested 1RM.
    estimate_max_reps: int | None = 10
    single_rep_is_tested: bool = True


LOGGING_TOLERANCE = Weight("0.1", Unit.KG)


class Lighter(Enum):
    """What main sets lighter than prescribed do (D18)."""

    HOLD = "hold"
    MISSED = "missed"
    COMPLETE = "complete"


@dataclass(frozen=True)
class CompletionRule:
    """When a workout counts for a track (section 8.3)."""

    missed_reps_advance: bool = True
    lighter: Lighter = Lighter.HOLD
    supplemental_required: bool = False
    # How far below its prescription a logged weight may be; in kilograms, as logged.
    tolerance: Weight = LOGGING_TOLERANCE


class WarmupRule(Enum):
    """Whether the warm-up sets of a week are planned (D6). `ALWAYS` refuses a preference
    that turns them off; a program with no warm-up has none in its weeks."""

    ALWAYS = "always"
    DEFAULT_ON = "default_on"
    DEFAULT_OFF = "default_off"


@dataclass(frozen=True)
class ProgramDefinition:
    """Everything the core knows about a program. Sessions are in day order; the first entry
    of `supplementals` is the default variant, and a variant no week mentions adds no sets.

    A state is written under one `revision` and the core refuses it under another, because a
    workout is judged against the plan this definition gave. Changing any value of a
    published definition therefore needs a new revision, and a migration of stored states."""

    slug: str
    revision: int
    tracks: tuple[Track, ...]
    sessions: tuple[Session, ...]
    training_max: TrainingMaxRule
    completion: CompletionRule
    supplementals: tuple[str, ...]
    warmup: WarmupRule
