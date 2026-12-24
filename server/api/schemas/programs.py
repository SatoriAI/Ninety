"""The choices a program offers and a planned week of it."""

from enum import StrEnum
from typing import Annotated, Literal

from ninety_engine.explaining import MOST_LINE_LENGTH
from ninety_engine.validating import MOST_PLATE_SIZES
from pydantic import BaseModel, BeforeValidator, Field
from pydantic_core import PydanticCustomError

from server.domain.programs.catalogue import PROGRAMS


def at_most(limit: int, what: str) -> BeforeValidator:
    """Refuses a longer value before anything in it is read. Without it a stranger decides how
    much work the items are. A `Field` limit would come after them, and into the contract."""

    def refuse_longer(value: object) -> object:
        if isinstance(value, (str, list, dict)) and len(value) > limit:
            raise PydanticCustomError("too_long", f"has at most {limit} {what}")
        return value

    return BeforeValidator(refuse_longer)


class Unit(StrEnum):
    KG = "kg"
    LB = "lb"


class Rounding(StrEnum):
    NEAREST_TIES_DOWN = "nearest_ties_down"
    NEAREST_TIES_UP = "nearest_ties_up"
    DOWN = "down"


class WarmupRule(StrEnum):
    ALWAYS = "always"
    DEFAULT_ON = "default_on"
    DEFAULT_OFF = "default_off"


class SetRole(StrEnum):
    WARMUP = "warmup"
    MAIN = "main"
    SUPPLEMENTAL = "supplemental"


class Outcome(StrEnum):
    COMPLETE = "complete"
    COMPLETE_MISSED = "complete_missed"
    SKIPPED = "skipped"


class Weight(BaseModel):
    """An exact weight. The amount is a decimal string and never a number, so that no client
    and no JSON parser can round it. A client prints it and never calculates with it."""

    amount: Annotated[
        str,
        Field(
            pattern=r"^[0-9]+(\.[0-9]+)?$",
            description="Plain digits with an optional fraction: no sign and no exponent.",
            examples=["82.5"],
        ),
        # Longer, it fits no line that derives a weight, and the engine refuses such a plan.
        at_most(MOST_LINE_LENGTH, "characters"),
    ]
    unit: Unit


class Explained(BaseModel):
    """A weight and the line that derives it. The engine builds both in one step; no weight a
    client is shown arrives without one."""

    weight: Weight
    explanation: Annotated[str, Field(examples=["TM 95 kg x 85% = 80.75 -> 80 kg"])]


class Plate(BaseModel):
    """A plate denomination."""

    weight: Weight
    pairs: Annotated[
        Annotated[int, Field(ge=1)] | None,
        Field(
            description="Pairs owned; `null` is as many as needed. A counted number is refused "
            "until the rules say what it does (D12)."
        ),
    ]


class Preferences(BaseModel):
    """What the user chooses for a program. It is always sent and returned whole. The unit of
    the bar is the user's unit: every plate, and every training max sent beside these
    preferences, is in it."""

    bar: Weight
    plates: Annotated[list[Plate], Field(min_length=1), at_most(MOST_PLATE_SIZES, "sizes")]
    tm_ratio: Annotated[
        int,
        Field(
            description="Percent of a one-rep max that becomes a training max; one of the "
            "program's `tm_ratios`. It is used when a training max is derived, never afterwards."
        ),
    ]
    supplemental: Annotated[str, Field(description="One of the program's `supplementals`.")]
    warmup: Annotated[bool, Field(description="Whether warm-up sets are planned.")]
    rounding: Rounding


class TrackOffer(BaseModel):
    """One progression of a program: a lift with its own training max and position."""

    track: str
    lift: Annotated[
        str, Field(description="Names the exercise. A lift trained two ways is two tracks.")
    ]
    name: str


class SessionOffer(BaseModel):
    """One routine of a program and the tracks trained in it, in order."""

    session: str
    name: str
    tracks: list[str]


class WeekOffer(BaseModel):
    """One week of a cycle."""

    week: Annotated[int, Field(description="Counts from 1.")]
    judged: Annotated[
        bool,
        Field(
            description="False for a deload: reps cannot be missed there and the week has no say "
            "in the training max."
        ),
    ]


class ProgramOffer(BaseModel):
    """A program a user can choose, with every choice it offers. In each list of choices the
    first entry is the default."""

    program: str
    revision: Annotated[
        int, Field(description="The revision of the definition plans are made from.")
    ]
    tracks: list[TrackOffer]
    sessions: Annotated[list[SessionOffer], Field(description="In day order.")]
    weeks: Annotated[
        list[WeekOffer],
        Field(
            description="The weeks of a cycle in the program's first stage, in order: the weeks "
            "`preview_program` can plan."
        ),
    ]
    tm_ratios: Annotated[list[int], Field(description="Percent of a one-rep max.")]
    supplementals: list[str]
    warmup: Annotated[
        WarmupRule, Field(description="`always` refuses preferences that turn the warm-up off.")
    ]
    roundings: list[Rounding]
    estimate_max_reps: Annotated[
        int | None,
        Field(description="The most reps an estimated one-rep max accepts; `null` is any number."),
    ]
    defaults: Annotated[
        list[Preferences],
        Field(
            description="The preferences a new user starts from, one entry per unit. A client "
            "copies the entry of the chosen unit and changes what the user changes."
        ),
    ]


class ProgramOfferPage(BaseModel):
    items: list[ProgramOffer]
    next_cursor: Annotated[str | None, Field(description="`null` on the last page.")]


class DirectTrainingMax(BaseModel):
    """A training max as entered: greater than 0, at most 2 decimal places, not rounded."""

    method: Literal["direct"]
    weight: Weight


class TestedOneRepMax(BaseModel):
    """A one-rep max that was lifted. The server derives the training max from it."""

    method: Literal["tested_1rm"]
    weight: Weight


class EstimatedOneRepMax(BaseModel):
    """A set of several reps. The server estimates the one-rep max and derives the training
    max from it."""

    method: Literal["estimated_1rm"]
    weight: Weight
    reps: Annotated[int, Field(ge=1, description="At most the program's `estimate_max_reps`.")]


class ProgramRequest(BaseModel):
    program: str
    preferences: Preferences
    training_maxes: Annotated[
        dict[
            str,
            Annotated[
                DirectTrainingMax | TestedOneRepMax | EstimatedOneRepMax,
                Field(discriminator="method"),
            ],
        ]
        | None,
        Field(
            description="One entry per track of the program, keyed by track slug. `null` takes "
            "the program's sample training maxes."
        ),
        at_most(max(len(program.tracks) for program in PROGRAMS.values()), "tracks"),
    ]


class PreviewRequest(ProgramRequest):
    week: Annotated[
        int,
        Field(
            ge=1,
            description="The week of the first cycle every track is planned in: one of the "
            "program's `weeks`.",
        ),
    ]


class QuotedSet(BaseModel):
    """A logged set that an explanation quotes."""

    position: Annotated[int, Field(description="The main set it was matched to, counted from 1.")]
    weight: Annotated[Weight, Field(description="As logged, quoted in the user's unit.")]
    reps: int
    prescribed_reps: int


class WeekResult(BaseModel):
    """A judged week the track has left in this cycle."""

    week: int
    outcome: Outcome
    amrap: Annotated[QuotedSet | None, Field(description="The AMRAP set, where one was logged.")]
    missed: Annotated[QuotedSet | None, Field(description="The first set short of its reps.")]


class TrackPosition(BaseModel):
    """Where a track stands: its training max and the session it does next."""

    track: str
    lift: str
    name: str
    training_max: Annotated[Explained, Field(description="With the line of its last change.")]
    cycle: Annotated[int, Field(description="Counts from 1.")]
    stage: Annotated[
        int,
        Field(description="Counts from 1. A program with one set scheme has one stage."),
    ]
    week: Annotated[
        int,
        Field(description="Counts from 1. One session of the track, not a calendar week."),
    ]
    results: Annotated[
        list[WeekResult],
        Field(
            description="The judged weeks the track has left in this cycle, with the sets its "
            "lines quote. They decide the training max when the cycle ends."
        ),
    ]


class SetPlan(BaseModel):
    """One set."""

    role: SetRole
    load: Annotated[
        Explained, Field(description="Rounded to a loadable weight, in the user's unit.")
    ]
    percent: Annotated[
        int, Field(description="Percent of the training max, as named in the explanation.")
    ]
    reps: Annotated[int, Field(description="A minimum when `amrap` is true.")]
    amrap: bool


class ExercisePlan(BaseModel):
    """A track's next session."""

    track: str
    lift: str
    name: str
    cycle: int
    stage: int
    week: int
    training_max: Annotated[Explained, Field(description="With the line of its last change.")]
    sets: list[SetPlan]
    note: Annotated[
        list[str],
        Field(description="The note pinned to the exercise in Hevy, line by line."),
    ]


class RoutinePlan(BaseModel):
    """One routine as planned: every weight with its explanation."""

    session: str
    name: str
    exercises: list[ExercisePlan]


class ProgramPreview(BaseModel):
    """A planned week. Nothing about it is stored."""

    program: str
    revision: int
    preferences: Preferences
    tracks: list[TrackPosition]
    routines: Annotated[list[RoutinePlan], Field(description="In day order.")]
