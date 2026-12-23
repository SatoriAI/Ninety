"""5/3/1 with BBB and FSL, as written in `docs/RULES-531.md`."""

from ninety_engine.program import (
    AddIncrements,
    CompletionRule,
    Keep,
    LiftSlug,
    Prescription,
    ProgramDefinition,
    Progression,
    ScaleTo,
    Session,
    SessionSlug,
    Stage,
    Step,
    Supplemental,
    Track,
    TrackSlug,
    TrainingMaxRule,
    WarmupRule,
    Week,
)
from ninety_engine.weights import Unit, Weight

UPPER = (Weight("2.5", Unit.KG), Weight(5, Unit.LB))
LOWER = (Weight(5, Unit.KG), Weight(10, Unit.LB))
WARMUP = (Prescription(40, 5), Prescription(50, 5), Prescription(60, 3))


def _loading(*main: Prescription) -> Week:
    first_set = main[0].percent
    return Week(
        main,
        warmup=WARMUP,
        supplemental=(
            Supplemental("bbb_50", (Prescription(50, 10, times=5),)),
            Supplemental("bbb_60", (Prescription(60, 10, times=5),)),
            Supplemental("bbb_70", (Prescription(70, 10, times=5),)),
            Supplemental("fsl", (Prescription(first_set, 5, times=5),)),
            Supplemental("fsl_amrap", (Prescription(first_set, 5, amrap=True),)),
        ),
    )


CYCLE = Stage(
    weeks=(
        _loading(Prescription(65, 5), Prescription(75, 5), Prescription(85, 5, amrap=True)),
        _loading(Prescription(70, 3), Prescription(80, 3), Prescription(90, 3, amrap=True)),
        _loading(Prescription(75, 5), Prescription(85, 3), Prescription(95, 1, amrap=True)),
        Week((Prescription(40, 5), Prescription(50, 5), Prescription(60, 5)), judged=False),
    ),
    progression=Progression(
        complete=Step(AddIncrements(1)),
        missed=Step(ScaleTo(90)),
        skipped=Step(Keep()),
    ),
)


def _lift(slug: str, name: str, increments: tuple[Weight, ...]) -> Track:
    return Track(TrackSlug(slug), LiftSlug(slug), name, increments, (CYCLE,))


LIFTS = (
    _lift("overhead_press", "Overhead press", UPPER),
    _lift("deadlift", "Deadlift", LOWER),
    _lift("bench_press", "Bench press", UPPER),
    _lift("squat", "Squat", LOWER),
)

FIVE_THREE_ONE = ProgramDefinition(
    slug="531",
    revision=1,
    tracks=LIFTS,
    sessions=tuple(Session(SessionSlug(lift.slug), lift.name, (lift.slug,)) for lift in LIFTS),
    training_max=TrainingMaxRule(
        ratios=(90, 85),
        grid=(Weight("0.5", Unit.KG), Weight(1, Unit.LB)),
    ),
    completion=CompletionRule(),
    supplementals=("none", "bbb_50", "bbb_60", "bbb_70", "fsl", "fsl_amrap"),
    warmup=WarmupRule.DEFAULT_ON,
)
