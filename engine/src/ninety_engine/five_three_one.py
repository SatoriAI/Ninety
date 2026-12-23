"""5/3/1 with BBB and FSL, as written in `docs/RULES-531.md`."""

from ninety_engine.program import (
    AddIncrements,
    CompletionRule,
    Keep,
    Prescription,
    ProgramDefinition,
    Progression,
    ScaleTo,
    Session,
    Stage,
    Step,
    Supplemental,
    Track,
    TrainingMaxRule,
    Week,
)
from ninety_engine.weights import Unit, Weight

UPPER = (Weight.of("2.5", Unit.KG), Weight.of(5, Unit.LB))
LOWER = (Weight.of(5, Unit.KG), Weight.of(10, Unit.LB))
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

LIFTS = (
    Track("overhead_press", "overhead_press", "Overhead press", UPPER, (CYCLE,)),
    Track("deadlift", "deadlift", "Deadlift", LOWER, (CYCLE,)),
    Track("bench_press", "bench_press", "Bench press", UPPER, (CYCLE,)),
    Track("squat", "squat", "Squat", LOWER, (CYCLE,)),
)

FIVE_THREE_ONE = ProgramDefinition(
    slug="531",
    tracks=LIFTS,
    sessions=tuple(Session(lift.slug, (lift.slug,)) for lift in LIFTS),
    training_max=TrainingMaxRule(
        ratios=(90, 85),
        grid=(Weight.of("0.5", Unit.KG), Weight.of(1, Unit.LB)),
    ),
    completion=CompletionRule(),
    supplementals=("none", "bbb_50", "bbb_60", "bbb_70", "fsl", "fsl_amrap"),
    warmup_by_default=True,
)
